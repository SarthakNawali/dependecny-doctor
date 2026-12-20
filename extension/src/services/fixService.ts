import * as crypto from "crypto";
import * as fs from "fs";
import * as path from "path";
import * as vscode from "vscode";
import { AnalysisViewModel, DiagnosisFinding } from "../types/analysis";
import { FIX_PREVIEW_SCHEME } from "../utils/constants";
import { DependencyDoctorError } from "../utils/errors";
import { buildGitHubBlobUrl, resolveSafeWorkspacePath } from "../utils/pathUtils";

export interface PreparedFixEdit {
  resolvedPath: string;
  lineNumber: number;
  originalLine: string;
  proposedLine: string;
  originalLineHash: string;
  proposedFullContent: string;
}

function sha256(text: string): string {
  return crypto.createHash("sha256").update(text, "utf8").digest("hex");
}

function assertPathInsideRootNoSymlinkEscape(
  rootPath: string,
  candidatePath: string,
  fsOps: Pick<typeof fs, "realpathSync"> = fs,
): string {
  const realRoot = fsOps.realpathSync(rootPath);
  const realTarget = fsOps.realpathSync(candidatePath);
  const rootCmp = process.platform === "win32" ? realRoot.toLowerCase() : realRoot;
  const targetCmp = process.platform === "win32" ? realTarget.toLowerCase() : realTarget;
  const prefix = rootCmp.endsWith(path.sep) ? rootCmp : `${rootCmp}${path.sep}`;
  if (targetCmp !== rootCmp && !targetCmp.startsWith(prefix)) {
    throw new DependencyDoctorError(
      "unsafe_path",
      "Refusing fix because target resolves outside the authorized workspace (possible symlink escape).",
    );
  }
  return realTarget;
}

function computeLineMigration(
  originalLine: string,
  codeExample: string | null | undefined,
): string | null {
  if (!codeExample) {
    return null;
  }
  const trimmed = codeExample.trim();

  // Pattern 1: result.<removed> → result.<candidate> (verify equivalent meaning)
  const propMatch = /^result\.([A-Za-z_$][\w$]*)\s+→\s+result\.([A-Za-z_$][\w$]*)/.exec(trimmed);
  if (propMatch) {
    const [, oldField, newField] = propMatch;
    const pattern = new RegExp(`\\.${oldField}\\b`, "g");
    const matches = originalLine.match(pattern);
    if (!matches || matches.length !== 1) {
      return null;
    }
    return originalLine.replace(pattern, `.${newField}`);
  }

  // Pattern 2: Symbol(...args) → new Symbol(...args)
  const ctorMatch = /^([A-Za-z_$][\w$]*)\(\.\.\.args\)\s+→\s+new\s+([A-Za-z_$][\w$]*)\(\.\.\.args\)$/.exec(
    trimmed,
  );
  if (ctorMatch && ctorMatch[1] === ctorMatch[2]) {
    const sym = ctorMatch[1];
    const callPattern = new RegExp(`(?<!new\\s+)\\b${sym}\\(`, "g");
    const matches = originalLine.match(callPattern);
    if (!matches || matches.length !== 1) {
      return null;
    }
    return originalLine.replace(callPattern, `new ${sym}(`);
  }

  return null;
}

export class FixPreviewContentProvider implements vscode.TextDocumentContentProvider, vscode.Disposable {
  private readonly contents = new Map<string, string>();
  private readonly changeEmitter = new vscode.EventEmitter<vscode.Uri>();
  public readonly onDidChange = this.changeEmitter.event;

  public setContent(uri: vscode.Uri, content: string): void {
    this.contents.set(uri.toString(), content);
    this.changeEmitter.fire(uri);
  }

  public provideTextDocumentContent(uri: vscode.Uri): string {
    return this.contents.get(uri.toString()) ?? "";
  }

  public dispose(): void {
    this.contents.clear();
    this.changeEmitter.dispose();
  }
}

export interface FixFsOps {
  existsSync: typeof fs.existsSync;
  lstatSync: typeof fs.lstatSync;
  realpathSync: typeof fs.realpathSync;
  readFileSync: typeof fs.readFileSync;
}

export class FixService {
  constructor(
    private readonly previewProvider: FixPreviewContentProvider,
    private readonly fsOps: FixFsOps = fs,
  ) {}

  public prepareLocalEdit(
    rootPath: string,
    finding: DiagnosisFinding,
  ): PreparedFixEdit | null {
    const resolved = resolveSafeWorkspacePath(rootPath, finding.path);
    if (!resolved) {
      throw new DependencyDoctorError(
        "unsafe_path",
        `Refusing path outside analyzed repository: ${finding.path}`,
      );
    }
    if (!this.fsOps.existsSync(resolved)) {
      throw new DependencyDoctorError(
        "file_not_found",
        `Target file does not exist in workspace: ${finding.path}`,
      );
    }
    const stat = this.fsOps.lstatSync(resolved);
    if (stat.isSymbolicLink()) {
      throw new DependencyDoctorError(
        "unsafe_path",
        `Refusing symbolic link target: ${finding.path}`,
      );
    }
    assertPathInsideRootNoSymlinkEscape(rootPath, resolved, this.fsOps);

    if (typeof finding.line !== "number" || finding.line <= 0) {
      return null;
    }

    const rawText = this.fsOps.readFileSync(resolved, "utf8");
    const eol = rawText.includes("\r\n") ? "\r\n" : "\n";
    const lines = rawText.split(/\r?\n/);
    const lineIdx = finding.line - 1;
    if (lineIdx < 0 || lineIdx >= lines.length) {
      return null;
    }

    const originalLine = lines[lineIdx];
    const proposedLine = computeLineMigration(originalLine, finding.code_example);
    if (!proposedLine || proposedLine === originalLine) {
      return null;
    }

    const updatedLines = [...lines];
    updatedLines[lineIdx] = proposedLine;

    return {
      resolvedPath: resolved,
      lineNumber: finding.line,
      originalLine,
      proposedLine,
      originalLineHash: sha256(originalLine),
      proposedFullContent: updatedLines.join(eol),
    };
  }

  public async previewFix(
    finding: DiagnosisFinding,
    analysis: AnalysisViewModel | undefined,
  ): Promise<void> {
    if (!analysis) {
      throw new DependencyDoctorError("no_analysis", "Run analysis before previewing fixes.");
    }

    if (analysis.source === "local" && analysis.repositoryRoot) {
      if (!vscode.workspace.isTrusted) {
        throw new DependencyDoctorError(
          "untrusted_workspace",
          "Fix preview for workspace edits requires a trusted workspace.",
        );
      }
      const prepared = this.prepareLocalEdit(analysis.repositoryRoot, finding);
      if (prepared) {
        const previewUri = vscode.Uri.parse(
          `${FIX_PREVIEW_SCHEME}://proposed/${encodeURIComponent(finding.path)}?case=${finding.case_id}&ts=${Date.now()}`,
        );
        this.previewProvider.setContent(previewUri, prepared.proposedFullContent);
        await vscode.commands.executeCommand(
          "vscode.diff",
          vscode.Uri.file(prepared.resolvedPath),
          previewUri,
          `Dependency Doctor Fix Preview: ${finding.path} (Line ${prepared.lineNumber})`,
        );
        return;
      }

      const resolved = resolveSafeWorkspacePath(analysis.repositoryRoot, finding.path);
      if (resolved && this.fsOps.existsSync(resolved)) {
        const doc = await vscode.workspace.openTextDocument(vscode.Uri.file(resolved));
        const pos = new vscode.Position(Math.max(0, (finding.line ?? 1) - 1), 0);
        await vscode.window.showTextDocument(doc, { selection: new vscode.Range(pos, pos) });
      }
    } else if (analysis.source === "github" && analysis.repositoryHtmlUrl) {
      const url = buildGitHubBlobUrl(
        analysis.repositoryHtmlUrl,
        analysis.headRef,
        finding.path,
        finding.line ?? undefined,
      );
      if (url) {
        await vscode.env.openExternal(vscode.Uri.parse(url));
      }
    }

    const summaryUri = vscode.Uri.parse(
      `${FIX_PREVIEW_SCHEME}://review/${encodeURIComponent(finding.path)}.md?case=${finding.case_id}&ts=${Date.now()}`,
    );
    const lines = [
      `# Suggested Fix Review: ${finding.path}${finding.line ? `:${finding.line}` : ""}`,
      "",
      analysis.source === "github"
        ? "> Note: GitHub pull request fixes are read-only previews."
        : "> Note: Manual review required before editing this file.",
      "",
      `- **Evidence**: ${finding.evidence}`,
      `- **Root Cause**: ${finding.root_cause}`,
      `- **Suggested Fix**: ${finding.suggested_fix}`,
      finding.code_example ? `- **Migration Example**: \`${finding.code_example}\`` : "",
      `- **Recommended Regression Test**: ${finding.regression_test}`,
    ]
      .filter(Boolean)
      .join("\n");

    this.previewProvider.setContent(summaryUri, lines);
    const previewDoc = await vscode.workspace.openTextDocument(summaryUri);
    await vscode.window.showTextDocument(previewDoc, {
      viewColumn: vscode.ViewColumn.Beside,
      preview: true,
    });
  }

  public async applyLocalFix(
    finding: DiagnosisFinding,
    analysis: AnalysisViewModel | undefined,
  ): Promise<boolean> {
    if (!vscode.workspace.isTrusted) {
      throw new DependencyDoctorError(
        "untrusted_workspace",
        "Refusing to apply fixes in an untrusted workspace.",
      );
    }
    if (!analysis || analysis.source !== "local" || !analysis.repositoryRoot) {
      throw new DependencyDoctorError(
        "read_only_remote_fix",
        "Suggested fixes can only be applied directly to a matching local workspace analysis.",
      );
    }
    if (analysis.stale) {
      throw new DependencyDoctorError(
        "stale_analysis",
        "The local analysis is stale because files changed. Reanalyze before applying fixes.",
      );
    }

    const prepared = this.prepareLocalEdit(analysis.repositoryRoot, finding);
    if (!prepared) {
      await this.previewFix(finding, analysis);
      vscode.window.showInformationMessage(
        "Dependency Doctor: This suggestion is guidance-only or ambiguous on the target line. Review and edit manually.",
      );
      return false;
    }

    const approval = await vscode.window.showWarningMessage(
      `Apply Dependency Doctor fix to ${finding.path} (line ${prepared.lineNumber})?\n\n${prepared.originalLine.trim()}  →  ${prepared.proposedLine.trim()}`,
      { modal: true },
      "Apply Edit",
    );
    if (approval !== "Apply Edit") {
      return false;
    }

    // Re-verify expected line hash right before creating WorkspaceEdit to reject race/stale edits.
    const rechecked = this.prepareLocalEdit(analysis.repositoryRoot, finding);
    if (!rechecked || rechecked.originalLineHash !== prepared.originalLineHash) {
      throw new DependencyDoctorError(
        "stale_fix_target",
        "Target line changed on disk before edit could be applied.",
      );
    }

    const fileUri = vscode.Uri.file(rechecked.resolvedPath);
    const doc = await vscode.workspace.openTextDocument(fileUri);
    const zeroLine = rechecked.lineNumber - 1;
    const currentLineText = doc.lineAt(zeroLine).text;
    if (sha256(currentLineText) !== prepared.originalLineHash) {
      throw new DependencyDoctorError(
        "stale_fix_target",
        "Open editor buffer differs from analyzed content. Save and reanalyze before applying fix.",
      );
    }

    const edit = new vscode.WorkspaceEdit();
    edit.replace(
      fileUri,
      new vscode.Range(zeroLine, 0, zeroLine, currentLineText.length),
      rechecked.proposedLine,
    );
    const applied = await vscode.workspace.applyEdit(edit);
    if (!applied) {
      throw new DependencyDoctorError("apply_failed", "VS Code rejected the WorkspaceEdit.");
    }
    return true;
  }
}

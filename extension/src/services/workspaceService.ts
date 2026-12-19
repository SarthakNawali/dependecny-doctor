import * as fs from "fs";
import * as path from "path";
import * as vscode from "vscode";
import { WorkspaceOption } from "../types/analysis";
import { DependencyDoctorError } from "../utils/errors";
import { buildGitHubBlobUrl, resolveSafeWorkspacePath } from "../utils/pathUtils";

function findGitRoot(startPath: string): string | null {
  let current = path.resolve(startPath);
  for (let depth = 0; depth < 8; depth += 1) {
    const gitEntry = path.join(current, ".git");
    if (fs.existsSync(gitEntry)) {
      return current;
    }
    const parent = path.dirname(current);
    if (parent === current) {
      break;
    }
    current = parent;
  }
  return null;
}

export class WorkspaceService {
  public listWorkspaces(): WorkspaceOption[] {
    const folders = vscode.workspace.workspaceFolders ?? [];
    const seen = new Set<string>();
    const options: WorkspaceOption[] = [];

    for (const folder of folders) {
      if (folder.uri.scheme !== "file") {
        continue;
      }
      const folderPath = folder.uri.fsPath;
      const gitRoot = findGitRoot(folderPath);
      const effectivePath = gitRoot ?? folderPath;
      const dedupeKey = process.platform === "win32" ? effectivePath.toLowerCase() : effectivePath;
      if (seen.has(dedupeKey)) {
        continue;
      }
      seen.add(dedupeKey);

      options.push({
        id: effectivePath,
        name: folder.name,
        path: effectivePath,
        isGitRepo: gitRoot !== null,
        hasUnsavedFiles: this.hasDirtyDocuments(effectivePath),
      });
    }

    return options;
  }

  public hasDirtyDocuments(rootPath: string): boolean {
    const normalizedRoot = process.platform === "win32" ? rootPath.toLowerCase() : rootPath;
    const prefix = normalizedRoot.endsWith(path.sep) ? normalizedRoot : `${normalizedRoot}${path.sep}`;

    return vscode.workspace.textDocuments.some((doc) => {
      if (!doc.isDirty || doc.uri.scheme !== "file") {
        return false;
      }
      const docPath = process.platform === "win32" ? doc.uri.fsPath.toLowerCase() : doc.uri.fsPath;
      return docPath === normalizedRoot || docPath.startsWith(prefix);
    });
  }

  public async saveDirtyDocuments(rootPath: string): Promise<number> {
    const normalizedRoot = process.platform === "win32" ? rootPath.toLowerCase() : rootPath;
    const prefix = normalizedRoot.endsWith(path.sep) ? normalizedRoot : `${normalizedRoot}${path.sep}`;
    let saved = 0;

    for (const doc of vscode.workspace.textDocuments) {
      if (!doc.isDirty || doc.uri.scheme !== "file") {
        continue;
      }
      const docPath = process.platform === "win32" ? doc.uri.fsPath.toLowerCase() : doc.uri.fsPath;
      if (docPath === normalizedRoot || docPath.startsWith(prefix)) {
        if (await doc.save()) {
          saved += 1;
        }
      }
    }
    return saved;
  }

  public async openLocalFile(rootPath: string, relativePath: string, line?: number): Promise<void> {
    const resolved = resolveSafeWorkspacePath(rootPath, relativePath);
    if (!resolved) {
      throw new DependencyDoctorError(
        "invalid_path",
        `Refusing to open file outside the analyzed repository: ${relativePath}`,
      );
    }
    if (!fs.existsSync(resolved)) {
      throw new DependencyDoctorError(
        "file_not_found",
        `File does not exist on disk in this workspace (it may have been deleted): ${relativePath}`,
      );
    }
    const doc = await vscode.workspace.openTextDocument(vscode.Uri.file(resolved));
    const options: vscode.TextDocumentShowOptions = {};
    if (typeof line === "number" && line > 0) {
      const zeroLine = Math.max(0, line - 1);
      const pos = new vscode.Position(zeroLine, 0);
      options.selection = new vscode.Range(pos, pos);
    }
    await vscode.window.showTextDocument(doc, options);
  }

  public async openGitHubFile(
    repoHtmlUrl: string,
    ref: string,
    relativePath: string,
    line?: number,
  ): Promise<void> {
    const blobUrl = buildGitHubBlobUrl(repoHtmlUrl, ref, relativePath, line);
    if (!blobUrl) {
      throw new DependencyDoctorError("invalid_url", `Cannot construct a safe GitHub URL for ${relativePath}.`);
    }
    await vscode.env.openExternal(vscode.Uri.parse(blobUrl));
  }

  public async openTrustedExternalUrl(rawUrl: string): Promise<void> {
    let parsed: URL;
    try {
      parsed = new URL(rawUrl);
    } catch {
      throw new DependencyDoctorError("invalid_url", "Invalid external URL.");
    }
    if (parsed.protocol !== "https:" || (parsed.hostname !== "github.com" && !parsed.hostname.endsWith(".github.com"))) {
      throw new DependencyDoctorError("untrusted_url", "Only HTTPS GitHub URLs can be opened externally.");
    }
    await vscode.env.openExternal(vscode.Uri.parse(parsed.toString()));
  }
}

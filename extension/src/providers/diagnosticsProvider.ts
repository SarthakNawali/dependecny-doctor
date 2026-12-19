import * as vscode from "vscode";
import { AnalysisViewModel } from "../types/analysis";
import { readExtensionConfig } from "../types/configuration";
import { resolveSafeWorkspacePath } from "../utils/pathUtils";

export const DIAGNOSTIC_SOURCE = "Dependency Doctor";

export class DiagnosticsProvider implements vscode.Disposable {
  private readonly collection: vscode.DiagnosticCollection;

  constructor() {
    this.collection = vscode.languages.createDiagnosticCollection("dependencyDoctor");
  }

  public dispose(): void {
    this.collection.dispose();
  }

  public clear(): void {
    this.collection.clear();
  }

  public updateFromAnalysis(result: AnalysisViewModel | undefined): void {
    this.collection.clear();
    const config = readExtensionConfig();
    if (!config.showInlineDiagnostics || !result || result.source !== "local" || !result.repositoryRoot) {
      return;
    }

    const byFile = new Map<string, vscode.Diagnostic[]>();
    const seenKeys = new Set<string>();

    const addDiagnostic = (
      relativePath: string,
      lineNumber: number | null | undefined,
      message: string,
      severity: vscode.DiagnosticSeverity,
      code: string,
    ): void => {
      if (!result.repositoryRoot || typeof lineNumber !== "number" || lineNumber <= 0) {
        return;
      }
      const absPath = resolveSafeWorkspacePath(result.repositoryRoot, relativePath);
      if (!absPath) {
        return;
      }
      const dedupeKey = `${absPath}:${lineNumber}:${code}:${message}`;
      if (seenKeys.has(dedupeKey)) {
        return;
      }
      seenKeys.add(dedupeKey);

      const zeroLine = Math.max(0, lineNumber - 1);
      const range = new vscode.Range(zeroLine, 0, zeroLine, 120);
      const diagnostic = new vscode.Diagnostic(range, message, severity);
      diagnostic.source = DIAGNOSTIC_SOURCE;
      diagnostic.code = code;

      const list = byFile.get(absPath) ?? [];
      list.push(diagnostic);
      byFile.set(absPath, list);
    };

    // Impact evidence has exact 1-based consumer line numbers.
    for (const impact of result.impactedFiles) {
      for (const ev of impact.evidence) {
        addDiagnostic(
          impact.path,
          ev.line,
          `${ev.message} (from ${impact.source})`,
          vscode.DiagnosticSeverity.Warning,
          ev.code,
        );
      }
    }

    // Changed symbols provide line locations in head when present.
    for (const change of result.changedFiles) {
      for (const sym of change.symbols) {
        const line = sym.head_line ?? sym.base_line;
        if (line && sym.removed_fields.length > 0) {
          addDiagnostic(
            change.path,
            line,
            `Exported symbol "${sym.name}" removed field(s): ${sym.removed_fields.join(", ")}`,
            vscode.DiagnosticSeverity.Information,
            "symbol_contract_change",
          );
        }
      }
    }

    // Static parser / analysis issues with source line numbers.
    for (const issue of result.issues) {
      if (issue.path && issue.line) {
        addDiagnostic(
          issue.path,
          issue.line,
          issue.message,
          vscode.DiagnosticSeverity.Warning,
          issue.code,
        );
      }
    }

    for (const [absPath, diagnostics] of byFile.entries()) {
      this.collection.set(vscode.Uri.file(absPath), diagnostics);
    }
  }
}

import * as vscode from "vscode";
import { COMMAND_IDS } from "../utils/constants";
import { DIAGNOSTIC_SOURCE } from "./diagnosticsProvider";

export class DependencyDoctorCodeActionProvider implements vscode.CodeActionProvider {
  public static readonly providedCodeActionKinds = [
    vscode.CodeActionKind.QuickFix,
  ];

  public provideCodeActions(
    _document: vscode.TextDocument,
    _range: vscode.Range | vscode.Selection,
    context: vscode.CodeActionContext,
  ): vscode.CodeAction[] {
    const doctorDiagnostics = context.diagnostics.filter(
      (diag) => diag.source === DIAGNOSTIC_SOURCE,
    );
    if (doctorDiagnostics.length === 0) {
      return [];
    }

    const openGraphAction = new vscode.CodeAction(
      "Dependency Doctor: Open Dependency Graph",
      vscode.CodeActionKind.QuickFix,
    );
    openGraphAction.command = {
      command: COMMAND_IDS.OPEN_GRAPH,
      title: "Open Dependency Graph",
    };
    openGraphAction.diagnostics = doctorDiagnostics;
    openGraphAction.isPreferred = true;

    const reanalyzeAction = new vscode.CodeAction(
      "Dependency Doctor: Reanalyze Local Changes",
      vscode.CodeActionKind.QuickFix,
    );
    reanalyzeAction.command = {
      command: COMMAND_IDS.ANALYZE_LOCAL,
      title: "Reanalyze Local Changes",
    };
    reanalyzeAction.diagnostics = doctorDiagnostics;

    const diagnoseAiAction = new vscode.CodeAction(
      "Dependency Doctor: Diagnose with AI",
      vscode.CodeActionKind.QuickFix,
    );
    diagnoseAiAction.command = {
      command: COMMAND_IDS.DIAGNOSE_AI,
      title: "Diagnose with AI",
    };
    diagnoseAiAction.diagnostics = doctorDiagnostics;

    return [openGraphAction, diagnoseAiAction, reanalyzeAction];
  }
}

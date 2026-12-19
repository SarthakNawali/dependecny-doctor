import * as vscode from "vscode";
import { DiagnosisFinding } from "../types/analysis";
import { DependencyDoctorController } from "../services/controller";

export async function runApplyFixCommand(
  controller: DependencyDoctorController,
  finding?: DiagnosisFinding,
): Promise<void> {
  if (!finding) {
    vscode.window.showInformationMessage(
      "Dependency Doctor: Select an AI finding in the Dependency Doctor panel to review or apply its suggested fix.",
    );
    return;
  }
  await controller.applySuggestedFix(finding);
}

import * as vscode from "vscode";
import { DependencyDoctorController } from "../services/controller";
import { DiagnosisFinding } from "../types/analysis";

export async function runPreviewFixCommand(
  controller: DependencyDoctorController,
  finding?: DiagnosisFinding,
): Promise<void> {
  if (!finding) {
    vscode.window.showInformationMessage(
      "Dependency Doctor: Select an AI finding in the Dependency Doctor panel to preview its suggested fix.",
    );
    return;
  }
  await controller.previewFix(finding);
}

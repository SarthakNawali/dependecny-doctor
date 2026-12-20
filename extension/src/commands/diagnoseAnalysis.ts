import { DependencyDoctorController } from "../services/controller";

export async function runDiagnoseAnalysisCommand(
  controller: DependencyDoctorController,
): Promise<void> {
  await controller.diagnoseWithAI();
}

import { DependencyDoctorController } from "../services/controller";

export async function runAnalyzeLocalCommand(controller: DependencyDoctorController): Promise<void> {
  await controller.analyzeLocal();
}

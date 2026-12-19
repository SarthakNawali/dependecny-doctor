import { DependencyDoctorController } from "../services/controller";

export async function runAnalyzePullRequestCommand(
  controller: DependencyDoctorController,
): Promise<void> {
  await controller.analyzePullRequest();
}

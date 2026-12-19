import { DependencyDoctorController } from "../services/controller";

export async function runDisconnectGithubCommand(
  controller: DependencyDoctorController,
): Promise<void> {
  await controller.disconnectGithub();
}

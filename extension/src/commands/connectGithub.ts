import { DependencyDoctorController } from "../services/controller";

export async function runConnectGithubCommand(controller: DependencyDoctorController): Promise<void> {
  await controller.connectGithub();
}

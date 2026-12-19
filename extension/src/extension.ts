import * as vscode from "vscode";
import { runAnalyzeLocalCommand } from "./commands/analyzeLocal";
import { runAnalyzePullRequestCommand } from "./commands/analyzePullRequest";
import { runApplyFixCommand } from "./commands/applyFix";
import { runConnectGithubCommand } from "./commands/connectGithub";
import { runDisconnectGithubCommand } from "./commands/disconnectGithub";
import { runOpenGraphCommand } from "./commands/openGraph";
import { DependencyDoctorCodeActionProvider } from "./providers/codeActionProvider";
import { DiagnosticsProvider } from "./providers/diagnosticsProvider";
import { SidebarProvider } from "./providers/sidebarProvider";
import { StatusBarProvider } from "./providers/statusBarProvider";
import { GraphPanelProvider } from "./providers/webviewProvider";
import { AnalysisService } from "./services/analysisService";
import { AnalysisStateService } from "./services/analysisStateService";
import { ApiService } from "./services/apiService";
import { AuthenticationService } from "./services/authenticationService";
import { BackendHealthService } from "./services/backendHealthService";
import { DependencyDoctorController } from "./services/controller";
import { FileWatcherService } from "./services/fileWatcher";
import { GithubService } from "./services/githubService";
import { WorkspaceService } from "./services/workspaceService";
import { DiagnosisFinding } from "./types/analysis";
import { readExtensionConfig } from "./types/configuration";
import { COMMAND_IDS, CONFIG_NAMESPACE, VIEW_IDS } from "./utils/constants";
import { logger } from "./utils/logger";

export async function activate(context: vscode.ExtensionContext): Promise<void> {
  logger.init(context);
  logger.info("Activating Dependency Doctor extension.");

  const confirmRemoteBackend = async (origin: string): Promise<boolean> => {
    const choice = await vscode.window.showWarningMessage(
      `Dependency Doctor is configured to send authenticated requests to non-loopback backend ${origin}. Do you trust this backend?`,
      { modal: true },
      "Trust and Continue",
    );
    return choice === "Trust and Continue";
  };

  const apiService = new ApiService();
  const healthService = new BackendHealthService(apiService);
  const authService = new AuthenticationService(context.secrets, apiService, confirmRemoteBackend);
  const githubService = new GithubService(apiService, authService, confirmRemoteBackend);
  const analysisService = new AnalysisService(apiService, authService, confirmRemoteBackend);
  const workspaceService = new WorkspaceService();

  const initialConfig = readExtensionConfig();
  const stateService = new AnalysisStateService(initialConfig, vscode.workspace.isTrusted);
  const controller = new DependencyDoctorController(
    stateService,
    healthService,
    authService,
    githubService,
    analysisService,
    workspaceService,
  );

  const diagnosticsProvider = new DiagnosticsProvider();
  const statusBarProvider = new StatusBarProvider();
  const sidebarProvider = new SidebarProvider(context.extensionUri, stateService, controller);
  const graphProvider = new GraphPanelProvider(context.extensionUri, stateService, controller);
  controller.setOpenGraphPanelCallback(() => graphProvider.openOrReveal());

  const fileWatcher = new FileWatcherService(stateService, () => controller.analyzeLocal());

  const stateSyncSubscription = stateService.onDidChange((snapshot) => {
    statusBarProvider.update(snapshot);
    diagnosticsProvider.updateFromAnalysis(snapshot.analysisResult);
  });

  const codeActionRegistration = vscode.languages.registerCodeActionsProvider(
    [
      { language: "typescript", scheme: "file" },
      { language: "typescriptreact", scheme: "file" },
      { language: "javascript", scheme: "file" },
      { language: "javascriptreact", scheme: "file" },
    ],
    new DependencyDoctorCodeActionProvider(),
    { providedCodeActionKinds: DependencyDoctorCodeActionProvider.providedCodeActionKinds },
  );

  context.subscriptions.push(
    controller,
    authService,
    stateService,
    diagnosticsProvider,
    statusBarProvider,
    sidebarProvider,
    graphProvider,
    fileWatcher,
    stateSyncSubscription,
    codeActionRegistration,
    vscode.window.registerUriHandler(authService),
    vscode.window.registerWebviewViewProvider(VIEW_IDS.SIDEBAR, sidebarProvider, {
      webviewOptions: { retainContextWhenHidden: true },
    }),
    vscode.commands.registerCommand(COMMAND_IDS.CONNECT_GITHUB, () =>
      runConnectGithubCommand(controller),
    ),
    vscode.commands.registerCommand(COMMAND_IDS.DISCONNECT_GITHUB, () =>
      runDisconnectGithubCommand(controller),
    ),
    vscode.commands.registerCommand(COMMAND_IDS.ANALYZE_LOCAL, () =>
      runAnalyzeLocalCommand(controller),
    ),
    vscode.commands.registerCommand(COMMAND_IDS.ANALYZE_PULL_REQUEST, () =>
      runAnalyzePullRequestCommand(controller),
    ),
    vscode.commands.registerCommand(COMMAND_IDS.OPEN_GRAPH, () =>
      runOpenGraphCommand(graphProvider),
    ),
    vscode.commands.registerCommand(COMMAND_IDS.REFRESH_ANALYSIS, () =>
      controller.refreshAnalysis(),
    ),
    vscode.commands.registerCommand(COMMAND_IDS.CLEAR_ANALYSIS, () => {
      stateService.clearAnalysis();
      diagnosticsProvider.clear();
    }),
    vscode.commands.registerCommand(COMMAND_IDS.APPLY_FIX, (finding?: DiagnosisFinding) =>
      runApplyFixCommand(controller, finding),
    ),
    vscode.commands.registerCommand(COMMAND_IDS.CHECK_BACKEND, async () => {
      await controller.checkBackendHealth(true);
      const health = stateService.getSnapshot().health;
      vscode.window.showInformationMessage(
        `Dependency Doctor Backends — Local: ${health.local.state} (${health.local.url}) | Cloud: ${health.cloud.state} (${health.cloud.url})`,
      );
    }),
    vscode.workspace.onDidChangeWorkspaceFolders(() => {
      controller.refreshWorkspaces();
    }),
    vscode.workspace.onDidChangeConfiguration((event) => {
      if (event.affectsConfiguration(CONFIG_NAMESPACE)) {
        const nextConfig = readExtensionConfig();
        stateService.applyConfig(nextConfig);
        diagnosticsProvider.updateFromAnalysis(stateService.getSnapshot().analysisResult);
        void controller.checkBackendHealth();
      }
    }),
    vscode.workspace.onDidGrantWorkspaceTrust(() => {
      stateService.setTrusted(true);
    }),
  );

  void controller.initialize();
}

export function deactivate(): void {
  logger.info("Dependency Doctor extension deactivated.");
}

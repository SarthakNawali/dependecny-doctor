import * as vscode from "vscode";
import {
  AnalysisLifecycleState,
  AnalysisMode,
  AnalysisViewModel,
  AuthState,
  BackendHealthSnapshot,
  WorkspaceOption,
} from "../types/analysis";
import { ExtensionConfig, readExtensionConfig } from "../types/configuration";
import { PullRequestInfo, RepositoryInfo } from "../types/github";
import { ExtensionStateSnapshot } from "../types/messages";

export class AnalysisStateService implements vscode.Disposable {
  private readonly onDidChangeEmitter = new vscode.EventEmitter<ExtensionStateSnapshot>();
  public readonly onDidChange = this.onDidChangeEmitter.event;

  private state: ExtensionStateSnapshot;
  private activeAnalysisController: AbortController | null = null;
  private activeRepoController: AbortController | null = null;
  private activePrController: AbortController | null = null;
  private analysisSeq = 0;

  constructor(initialConfig: ExtensionConfig = readExtensionConfig(), trusted = true) {
    this.state = {
      mode: "local",
      trusted,
      health: {
        local: { state: "disconnected", url: initialConfig.localBackendUrl },
        cloud: { state: "disconnected", url: initialConfig.cloudBackendUrl },
      },
      auth: { status: "signed_out" },
      workspaces: [],
      repositories: [],
      repositoriesLoading: false,
      pullRequests: [],
      pullRequestsLoading: false,
      pullRequestStateFilter: "open",
      analysisStatus: "idle",
      enableAIDiagnosis: initialConfig.enableAIDiagnosis,
      graphLayout: initialConfig.graphLayout,
    };
  }

  public dispose(): void {
    this.cancelAnalysis();
    this.activeRepoController?.abort();
    this.activePrController?.abort();
    this.onDidChangeEmitter.dispose();
  }

  public getSnapshot(): ExtensionStateSnapshot {
    return { ...this.state };
  }

  public setTrusted(trusted: boolean): void {
    this.state = { ...this.state, trusted };
    this.emit();
  }

  public applyConfig(config: ExtensionConfig): void {
    this.state = {
      ...this.state,
      enableAIDiagnosis: config.enableAIDiagnosis,
      graphLayout: config.graphLayout,
      health: {
        local: { ...this.state.health.local, url: config.localBackendUrl },
        cloud: { ...this.state.health.cloud, url: config.cloudBackendUrl },
      },
    };
    this.emit();
  }

  public setMode(mode: AnalysisMode): void {
    if (this.state.mode === mode) {
      return;
    }
    this.cancelAnalysis();
    const keepResult = this.state.analysisResult?.source === mode ? this.state.analysisResult : undefined;
    this.state = {
      ...this.state,
      mode,
      analysisResult: keepResult,
      analysisStatus: keepResult ? (keepResult.complete ? "success" : "incomplete") : "idle",
      analysisError: undefined,
      selectedNodeId: undefined,
    };
    this.emit();
  }

  public setHealth(health: BackendHealthSnapshot): void {
    this.state = { ...this.state, health };
    this.emit();
  }

  public setAuth(auth: AuthState): void {
    if (auth.status === "signed_out") {
      this.activeRepoController?.abort();
      this.activePrController?.abort();
      const clearResult = this.state.analysisResult?.source === "github";
      this.state = {
        ...this.state,
        auth,
        repositories: [],
        repositoriesLoading: false,
        repositoriesError: undefined,
        selectedRepository: undefined,
        pullRequests: [],
        pullRequestsLoading: false,
        pullRequestsError: undefined,
        selectedPullRequest: undefined,
        analysisResult: clearResult ? undefined : this.state.analysisResult,
        analysisStatus: clearResult ? "idle" : this.state.analysisStatus,
      };
    } else {
      this.state = { ...this.state, auth };
    }
    this.emit();
  }

  public setWorkspaces(workspaces: WorkspaceOption[]): void {
    const stillValid = workspaces.some((w) => w.path === this.state.selectedWorkspacePath);
    const defaultWorkspace =
      (stillValid ? this.state.selectedWorkspacePath : undefined) ??
      workspaces.find((w) => w.isGitRepo)?.path ??
      workspaces[0]?.path;

    this.state = {
      ...this.state,
      workspaces,
      selectedWorkspacePath: defaultWorkspace,
    };
    this.emit();
  }

  public selectWorkspace(workspacePath: string): void {
    if (this.state.selectedWorkspacePath === workspacePath) {
      return;
    }
    const resultMatches =
      this.state.analysisResult?.source === "local" &&
      this.state.analysisResult.repositoryRoot === workspacePath;
    this.state = {
      ...this.state,
      selectedWorkspacePath: workspacePath,
      analysisResult: resultMatches ? this.state.analysisResult : undefined,
      analysisStatus: resultMatches ? this.state.analysisStatus : "idle",
      analysisError: undefined,
      selectedNodeId: undefined,
    };
    this.emit();
  }

  public beginRepositoryLoad(): AbortSignal {
    this.activeRepoController?.abort();
    this.activeRepoController = new AbortController();
    this.state = {
      ...this.state,
      repositoriesLoading: true,
      repositoriesError: undefined,
    };
    this.emit();
    return this.activeRepoController.signal;
  }

  public setRepositoriesResult(repositories: RepositoryInfo[], error?: string): void {
    const stillSelected = repositories.find((r) => r.full_name === this.state.selectedRepository?.full_name);
    this.state = {
      ...this.state,
      repositories,
      repositoriesLoading: false,
      repositoriesError: error,
      selectedRepository: stillSelected,
    };
    this.emit();
  }

  public selectRepository(fullName: string): RepositoryInfo | undefined {
    const repo = this.state.repositories.find((r) => r.full_name === fullName);
    if (!repo || repo.full_name === this.state.selectedRepository?.full_name) {
      return repo;
    }
    this.activePrController?.abort();
    if (this.state.mode === "github") {
      this.cancelAnalysis();
    }
    const clearResult = this.state.analysisResult?.source === "github";
    this.state = {
      ...this.state,
      selectedRepository: repo,
      pullRequests: [],
      pullRequestsError: undefined,
      selectedPullRequest: undefined,
      analysisResult: clearResult ? undefined : this.state.analysisResult,
      analysisStatus: clearResult ? "idle" : this.state.analysisStatus,
      analysisError: undefined,
      selectedNodeId: undefined,
    };
    this.emit();
    return repo;
  }

  public beginPullRequestLoad(stateFilter?: "open" | "closed" | "all"): AbortSignal {
    this.activePrController?.abort();
    this.activePrController = new AbortController();
    this.state = {
      ...this.state,
      pullRequestStateFilter: stateFilter ?? this.state.pullRequestStateFilter,
      pullRequestsLoading: true,
      pullRequestsError: undefined,
    };
    this.emit();
    return this.activePrController.signal;
  }

  public setPullRequestsResult(pullRequests: PullRequestInfo[], error?: string): void {
    const existing = pullRequests.find((pr) => pr.number === this.state.selectedPullRequest?.number);
    this.state = {
      ...this.state,
      pullRequests,
      pullRequestsLoading: false,
      pullRequestsError: error,
      selectedPullRequest: existing,
    };
    this.emit();
  }

  public selectPullRequest(prNumber: number): PullRequestInfo | undefined {
    const pr = this.state.pullRequests.find((item) => item.number === prNumber);
    if (!pr) {
      return undefined;
    }
    const matchesResult =
      this.state.analysisResult?.source === "github" &&
      this.state.analysisResult.repository === this.state.selectedRepository?.full_name &&
      this.state.analysisResult.pullRequestNumber === prNumber;

    const headChanged =
      matchesResult && this.state.analysisResult && this.state.analysisResult.headRef !== pr.head_sha;

    this.state = {
      ...this.state,
      selectedPullRequest: pr,
      analysisResult: matchesResult
        ? headChanged && this.state.analysisResult
          ? { ...this.state.analysisResult, stale: true }
          : this.state.analysisResult
        : this.state.analysisResult?.source === "github"
          ? undefined
          : this.state.analysisResult,
      analysisStatus: matchesResult ? this.state.analysisStatus : "idle",
      analysisError: undefined,
      selectedNodeId: undefined,
    };
    this.emit();
    return pr;
  }

  public beginAnalysis(stage: string): { requestId: number; signal: AbortSignal } {
    this.activeAnalysisController?.abort();
    this.activeAnalysisController = new AbortController();
    this.analysisSeq += 1;
    this.state = {
      ...this.state,
      analysisStatus: "analyzing",
      analysisStage: stage,
      analysisError: undefined,
    };
    this.emit();
    return { requestId: this.analysisSeq, signal: this.activeAnalysisController.signal };
  }

  public completeAnalysis(requestId: number, result: AnalysisViewModel): boolean {
    if (requestId !== this.analysisSeq) {
      return false;
    }
    this.activeAnalysisController = null;
    const status: AnalysisLifecycleState = result.complete ? "success" : "incomplete";
    this.state = {
      ...this.state,
      mode: result.source,
      analysisStatus: status,
      analysisStage: undefined,
      analysisError: undefined,
      analysisResult: result,
      // Start at an actionable call site, even if the first change was a deletion.
      selectedNodeId:
        result.impactedFiles.find((impact) => impact.evidence.length > 0)?.path ??
        result.directFiles[0] ??
        result.changedFiles[0]?.path,
    };
    this.emit();
    return true;
  }

  public failAnalysis(requestId: number, message: string, cancelled = false): boolean {
    if (requestId !== this.analysisSeq) {
      return false;
    }
    this.activeAnalysisController = null;
    this.state = {
      ...this.state,
      analysisStatus: cancelled ? "cancelled" : "error",
      analysisStage: undefined,
      analysisError: cancelled ? undefined : message,
    };
    this.emit();
    return true;
  }

  public cancelAnalysis(): void {
    if (this.activeAnalysisController) {
      this.analysisSeq += 1;
      this.activeAnalysisController.abort();
      this.activeAnalysisController = null;
      this.state = {
        ...this.state,
        analysisStatus: "cancelled",
        analysisStage: undefined,
      };
      this.emit();
    }
  }

  public clearAnalysis(): void {
    this.cancelAnalysis();
    this.state = {
      ...this.state,
      analysisStatus: "idle",
      analysisStage: undefined,
      analysisError: undefined,
      analysisResult: undefined,
      selectedNodeId: undefined,
    };
    this.emit();
  }

  public markLocalResultStale(): void {
    if (
      this.state.analysisResult?.source === "local" &&
      !this.state.analysisResult.stale
    ) {
      this.state = {
        ...this.state,
        analysisResult: {
          ...this.state.analysisResult,
          stale: true,
        },
      };
      this.emit();
    }
  }

  public selectNode(nodeId?: string): void {
    this.state = { ...this.state, selectedNodeId: nodeId };
    this.emit();
  }

  private emit(): void {
    this.onDidChangeEmitter.fire(this.getSnapshot());
  }
}

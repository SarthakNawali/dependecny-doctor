import { ExtensionStateSnapshot, WebviewToExtensionMessage } from "../types";

export function useGithub(
  state: ExtensionStateSnapshot,
  postMessage: (msg: WebviewToExtensionMessage) => void,
) {
  return {
    auth: state.auth,
    repositories: state.repositories,
    repositoriesLoading: state.repositoriesLoading,
    repositoriesError: state.repositoriesError,
    selectedRepository: state.selectedRepository,
    pullRequests: state.pullRequests,
    pullRequestsLoading: state.pullRequestsLoading,
    pullRequestsError: state.pullRequestsError,
    pullRequestStateFilter: state.pullRequestStateFilter,
    selectedPullRequest: state.selectedPullRequest,
    connect: () => postMessage({ type: "connectGithub" }),
    disconnect: () => postMessage({ type: "disconnectGithub" }),
    openAppSetup: () => postMessage({ type: "openGithubAppSetup" }),
    refreshRepositories: () => postMessage({ type: "loadRepositories" }),
    selectRepository: (fullName: string) => postMessage({ type: "selectRepository", fullName }),
    loadPullRequests: (prState?: "open" | "closed" | "all") =>
      postMessage({ type: "loadPullRequests", state: prState }),
    selectPullRequest: (number: number) => postMessage({ type: "selectPullRequest", number }),
    openExternalUrl: (url: string) => postMessage({ type: "openExternalUrl", url }),
  };
}

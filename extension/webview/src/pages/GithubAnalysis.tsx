import { AnalyzeButton } from "../components/AnalyzeButton";
import { GithubConnect } from "../components/GithubConnect";
import { PullRequestSelector } from "../components/PullRequestSelector";
import { RepositorySelector } from "../components/RepositorySelector";
import { useGithub } from "../hooks/useGithub";
import { ExtensionStateSnapshot, WebviewToExtensionMessage } from "../types";

interface GithubAnalysisProps {
  state: ExtensionStateSnapshot;
  isAnalyzing: boolean;
  postMessage: (msg: WebviewToExtensionMessage) => void;
}

export function GithubAnalysis({ state, isAnalyzing, postMessage }: GithubAnalysisProps) {
  const gh = useGithub(state, postMessage);
  const cloudConnected = state.health.cloud.state === "connected";
  const canAnalyze = Boolean(
    cloudConnected &&
      gh.auth.status === "authenticated" &&
      gh.selectedRepository &&
      gh.selectedPullRequest,
  );

  return (
    <div className="flex flex-col gap-2.5">
      <GithubConnect
        auth={gh.auth}
        cloudState={state.health.cloud.state}
        cloudUrl={state.health.cloud.url}
        cloudDetail={state.health.cloud.detail}
        onConnect={gh.connect}
        onDisconnect={gh.disconnect}
        onOpenSetup={gh.openAppSetup}
      />

      {gh.auth.status === "authenticated" && (
        <>
          <RepositorySelector
            repositories={gh.repositories}
            selected={gh.selectedRepository}
            loading={gh.repositoriesLoading}
            error={gh.repositoriesError}
            onRefresh={gh.refreshRepositories}
            onSelect={gh.selectRepository}
          />

          {gh.selectedRepository && (
            <PullRequestSelector
              pullRequests={gh.pullRequests}
              selected={gh.selectedPullRequest}
              stateFilter={gh.pullRequestStateFilter}
              loading={gh.pullRequestsLoading}
              error={gh.pullRequestsError}
              onFilterChange={(nextState) => gh.loadPullRequests(nextState)}
              onRefresh={() => gh.loadPullRequests()}
              onSelect={gh.selectPullRequest}
              onOpenExternal={gh.openExternalUrl}
            />
          )}

          <AnalyzeButton
            label="Analyze PR"
            disabled={!canAnalyze}
            isAnalyzing={isAnalyzing}
            onAnalyze={() => postMessage({ type: "analyzePullRequest" })}
            onCancel={() => postMessage({ type: "cancelAnalysis" })}
          />
        </>
      )}
    </div>
  );
}

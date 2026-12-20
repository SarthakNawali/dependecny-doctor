import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import App from "../App";
import { AIDiagnosis } from "../components/AIDiagnosis";
import { BackendStatus } from "../components/BackendStatus";
import { DependencyGraph } from "../graph/DependencyGraph";
import { Dashboard } from "../pages/Dashboard";
import { layoutGraph } from "../graph/graphLayout";
import { AnalysisViewModel, ExtensionStateSnapshot } from "../types";

const SAMPLE_ANALYSIS: AnalysisViewModel = {
  id: "a1",
  source: "github",
  repository: "example/shop",
  repositoryHtmlUrl: "https://github.com/example/shop",
  pullRequestNumber: 5,
  pullRequestTitle: "Rename user_id to customer_id",
  baseRef: "base123",
  headRef: "head456",
  riskLevel: "high",
  riskReason: "src/checkout.ts still accesses removed field user_id.",
  blastRadius: 4,
  complete: true,
  warnings: [],
  changedFiles: [
    {
      path: "src/auth.ts",
      status: "modified",
      symbols: [],
      risk: "medium",
      reason: "Return contract changed.",
    },
  ],
  impactedFiles: [
    {
      path: "src/checkout.ts",
      source: "src/auth.ts",
      relation: "direct",
      chain: ["src/checkout.ts", "src/auth.ts"],
      evidence: [
        {
          code: "removed_field",
          line: 3,
          symbol: "getUser",
          field: "user_id",
          message: "getUser no longer returns user_id",
        },
      ],
      risk: "high",
      reason: "Direct consumer breaks on removed field.",
    },
    {
      path: "src/orders.ts",
      source: "src/auth.ts",
      relation: "indirect",
      chain: ["src/orders.ts", "src/checkout.ts", "src/auth.ts"],
      evidence: [],
      risk: "medium",
      reason: "Indirect dependency.",
    },
  ],
  directFiles: ["src/checkout.ts", "src/profile.ts"],
  indirectFiles: ["src/orders.ts", "src/dashboard.ts"],
  nodes: [
    {
      id: "src/auth.ts",
      fileName: "auth.ts",
      directory: "src",
      changeStatus: "modified",
      impactRole: "unaffected",
      diagnosticsCount: 0,
      otherImportsCount: 0,
      evidenceCount: 0,
      inCycle: false,
    },
    {
      id: "src/checkout.ts",
      fileName: "checkout.ts",
      directory: "src",
      changeStatus: "unchanged",
      impactRole: "direct",
      diagnosticsCount: 0,
      otherImportsCount: 0,
      evidenceCount: 1,
      inCycle: false,
    },
    {
      id: "src/email.ts",
      fileName: "email.ts",
      directory: "src",
      changeStatus: "unchanged",
      impactRole: "unaffected",
      diagnosticsCount: 0,
      otherImportsCount: 0,
      evidenceCount: 0,
      inCycle: false,
    },
  ],
  edges: [
    {
      id: "src/checkout.ts__src/auth.ts",
      source: "src/checkout.ts",
      target: "src/auth.ts",
      symbols: ["getUser"],
      importCount: 1,
      isCycleEdge: false,
    },
  ],
  circularGroups: [],
  issues: [],
  analyzedAt: "2026-12-19T08:00:00Z",
  stale: false,
};

const BASE_SNAPSHOT: ExtensionStateSnapshot = {
  mode: "github",
  trusted: true,
  health: {
    local: { state: "connected", url: "http://127.0.0.1:8000" },
    cloud: { state: "connected", url: "http://127.0.0.1:8001" },
  },
  auth: {
    status: "authenticated",
    user: { id: 1, login: "SarthakNawali" },
  },
  workspaces: [],
  repositories: [
    {
      id: 1,
      name: "shop",
      full_name: "example/shop",
      owner: "example",
      private: true,
      default_branch: "main",
      html_url: "https://github.com/example/shop",
    },
  ],
  repositoriesLoading: false,
  selectedRepository: {
    id: 1,
    name: "shop",
    full_name: "example/shop",
    owner: "example",
    private: true,
    default_branch: "main",
    html_url: "https://github.com/example/shop",
  },
  pullRequests: [
    {
      number: 5,
      title: "Rename user_id to customer_id",
      state: "open",
      base_ref: "main",
      base_sha: "base123",
      head_ref: "feat",
      head_sha: "head456",
    },
  ],
  pullRequestsLoading: false,
  pullRequestStateFilter: "open",
  selectedPullRequest: {
    number: 5,
    title: "Rename user_id to customer_id",
    state: "open",
    base_ref: "main",
    base_sha: "base123",
    head_ref: "feat",
    head_sha: "head456",
  },
  analysisStatus: "success",
  analysisResult: SAMPLE_ANALYSIS,
  aiState: { status: "disabled" },
  selectedNodeId: "src/checkout.ts",
  enableAIDiagnosis: false,
  graphLayout: "hierarchical",
};

describe("Dependency Doctor Webview UI", () => {
  it("renders sidebar with authenticated GitHub user, risk badge, and impact counts", () => {
    render(<App surfaceOverride="sidebar" initialSnapshot={BASE_SNAPSHOT} />);

    expect(screen.getByText("@SarthakNawali")).toBeInTheDocument();
    expect(screen.getByText("High Risk")).toBeInTheDocument();
    expect(screen.getByText("Open Dependency Graph")).toBeInTheDocument();
    expect(screen.getByText(/Static dependency analysis is ready/i)).toBeInTheDocument();
  });

  it("renders full dashboard and graph filter controls cleanly", () => {
    const onSelect = vi.fn();
    render(
      <DependencyGraph
        analysis={SAMPLE_ANALYSIS}
        defaultLayout="hierarchical"
        selectedNodeId="src/checkout.ts"
        onSelectNode={onSelect}
      />,
    );

    expect(screen.getByText("Showing 3 of 3 files • 1 of 1 edges")).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Show unaffected"));
    expect(screen.getByText("Showing 2 of 3 files • 1 of 1 edges")).toBeInTheDocument();
  });

  it("arranges disconnected nodes in a multi-column grid instead of a single vertical column", () => {
    const eightDisconnectedNodes = Array.from({ length: 8 }, (_, idx) => ({
      id: `src/file${idx}.ts`,
      fileName: `file${idx}.ts`,
      directory: "src",
      changeStatus: idx === 0 ? ("modified" as const) : ("unchanged" as const),
      impactRole: "unaffected" as const,
      diagnosticsCount: 0,
      otherImportsCount: 0,
      evidenceCount: 0,
      inCycle: false,
    }));

    const laidOut = layoutGraph(eightDisconnectedNodes, [], "hierarchical");
    const uniqueX = new Set(laidOut.flowNodes.map((n) => n.position.x));
    const uniqueY = new Set(laidOut.flowNodes.map((n) => n.position.y));
    expect(uniqueX.size).toBeGreaterThan(1);
    expect(uniqueY.size).toBeGreaterThan(1);
  });

  it("renders 6-file fixture edges and empty-edge notice accurately", () => {
    const sixNodes = [
      "src/auth.ts",
      "src/checkout.ts",
      "src/profile.ts",
      "src/orders.ts",
      "src/dashboard.ts",
      "src/email.ts",
    ].map((id) => ({
      id,
      fileName: id.split("/")[1],
      directory: "src",
      changeStatus: id === "src/auth.ts" ? ("modified" as const) : ("unchanged" as const),
      impactRole:
        id === "src/checkout.ts" || id === "src/profile.ts"
          ? ("direct" as const)
          : id === "src/orders.ts" || id === "src/dashboard.ts"
            ? ("indirect" as const)
            : ("unaffected" as const),
      diagnosticsCount: 0,
      otherImportsCount: 0,
      evidenceCount: 0,
      inCycle: false,
    }));
    const fourEdges = [
      { id: "checkout->auth", source: "src/checkout.ts", target: "src/auth.ts", symbols: ["getUser"], importCount: 1, isCycleEdge: false },
      { id: "profile->auth", source: "src/profile.ts", target: "src/auth.ts", symbols: ["getUser"], importCount: 1, isCycleEdge: false },
      { id: "orders->checkout", source: "src/orders.ts", target: "src/checkout.ts", symbols: ["checkoutTotal"], importCount: 1, isCycleEdge: false },
      { id: "dashboard->profile", source: "src/dashboard.ts", target: "src/profile.ts", symbols: ["loadProfile"], importCount: 1, isCycleEdge: false },
    ];

    const laidOut = layoutGraph(sixNodes, fourEdges, "hierarchical", "src/checkout.ts");
    expect(laidOut.flowNodes).toHaveLength(6);
    expect(laidOut.flowEdges).toHaveLength(4);
    expect(laidOut.flowNodes.find((n) => n.id === "src/auth.ts")?.data.relationToSelected).toBe("dependency");
    expect(laidOut.flowNodes.find((n) => n.id === "src/orders.ts")?.data.relationToSelected).toBe("dependent");

    render(
      <DependencyGraph
        analysis={{ ...SAMPLE_ANALYSIS, nodes: sixNodes, edges: [] }}
        defaultLayout="hierarchical"
        onSelectNode={vi.fn()}
      />,
    );
    expect(
      screen.getByText(/No local TypeScript\/JavaScript import edges were resolved/i),
    ).toBeInTheDocument();
  });

  it("handles cyclic graphs in layoutGraph without errors", () => {
    const cyclicEdges = [
      { id: "a->b", source: "src/auth.ts", target: "src/checkout.ts", symbols: [], importCount: 1, isCycleEdge: true },
      { id: "b->a", source: "src/checkout.ts", target: "src/auth.ts", symbols: [], importCount: 1, isCycleEdge: true },
    ];
    const hierarchical = layoutGraph(SAMPLE_ANALYSIS.nodes, cyclicEdges, "hierarchical", "src/auth.ts");
    const radial = layoutGraph(SAMPLE_ANALYSIS.nodes, cyclicEdges, "radial", "src/auth.ts");

    expect(hierarchical.flowNodes).toHaveLength(3);
    expect(radial.flowNodes).toHaveLength(3);
  });

  it("displays AI diagnosis findings when available and falls back honestly when unavailable", () => {
    const onHighlightNode = vi.fn();
    const onPreviewFix = vi.fn();
    const onCopyTest = vi.fn();

    const { rerender } = render(
      <AIDiagnosis
        analysis={SAMPLE_ANALYSIS}
        aiState={{ status: "unavailable", error: "AI diagnosis service is currently unavailable." }}
        enableAIDiagnosis
        onDiagnose={vi.fn()}
        onCancel={vi.fn()}
        onOpenSettings={vi.fn()}
        onHighlightNode={onHighlightNode}
        onOpenFile={vi.fn()}
        onPreviewFix={onPreviewFix}
        onApplyFix={vi.fn()}
        onCopyTest={onCopyTest}
      />,
    );
    expect(screen.getByText(/AI diagnosis service is currently unavailable/i)).toBeInTheDocument();

    rerender(
      <AIDiagnosis
        analysis={SAMPLE_ANALYSIS}
        aiState={{
          status: "success",
          result: {
            analysisId: SAMPLE_ANALYSIS.id,
            source: "github",
            repository: "example/shop",
            pullRequestNumber: 5,
            baseRef: "base123",
            headRef: "head456",
            backendStatus: "ok",
            findings: [
              {
                id: "case-1",
                caseId: 1,
                code: "removed_field",
                severity: "high",
                title: 'Removed field "user_id"',
                rootCause: "checkout.ts still reads user_id.",
                suggestedFix: "Switch reads to customer_id.",
                regressionTest: "Assert checkout handles customer_id.",
                path: "src/checkout.ts",
                source: "src/auth.ts",
                line: 3,
                evidence: "getUser no longer returns user_id",
                codeExample: "result.user_id → result.customer_id",
                chain: ["src/checkout.ts", "src/auth.ts"],
              },
            ],
            suggestedFixes: [
              {
                id: "fix-1",
                findingId: "case-1",
                caseId: 1,
                title: 'Fix for Removed field "user_id"',
                description: "Switch reads to customer_id.",
                filePath: "src/checkout.ts",
                line: 3,
                codeExample: "result.user_id → result.customer_id",
                canAutoApply: false,
                readOnlyReason: "Remote GitHub PR suggestions are read-only.",
              },
            ],
            recommendedTests: [
              {
                id: "test-1",
                findingId: "case-1",
                caseId: 1,
                targetFile: "src/checkout.ts",
                sourceFile: "src/auth.ts",
                description: "Assert checkout handles customer_id.",
              },
            ],
            analysisComplete: true,
            warnings: [],
            diagnosedAt: "2026-12-20T00:00:00Z",
            stale: false,
          },
        }}
        enableAIDiagnosis
        onDiagnose={vi.fn()}
        onCancel={vi.fn()}
        onOpenSettings={vi.fn()}
        onHighlightNode={onHighlightNode}
        onOpenFile={vi.fn()}
        onPreviewFix={onPreviewFix}
        onApplyFix={vi.fn()}
        onCopyTest={onCopyTest}
      />,
    );

    expect(screen.getByText(/AI Findings \(1\)/i)).toBeInTheDocument();
    fireEvent.click(screen.getByText("Highlight in Graph"));
    expect(onHighlightNode).toHaveBeenCalledWith("src/checkout.ts");
    fireEvent.click(screen.getByText("Preview Fix"));
    expect(onPreviewFix).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByText("Copy"));
    expect(onCopyTest).toHaveBeenCalledTimes(1);
  });

  it("displays independent connecting, online, and offline backend states accurately", () => {
    const onRefresh = vi.fn();
    const { rerender } = render(
      <BackendStatus
        health={{
          local: { state: "connecting", url: "http://127.0.0.1:8000" },
          cloud: { state: "connected", url: "http://127.0.0.1:8001", service: "cloud", version: "0.1.0" },
        }}
        onRefresh={onRefresh}
      />,
    );

    expect(screen.getByText("Checking")).toBeInTheDocument();
    expect(screen.getByText("Online")).toBeInTheDocument();

    rerender(
      <BackendStatus
        health={{
          local: { state: "connected", url: "http://127.0.0.1:8000", service: "local", version: "1.0.0" },
          cloud: { state: "unavailable", url: "http://127.0.0.1:8001", detail: "ECONNREFUSED" },
        }}
        onRefresh={onRefresh}
      />,
    );

    expect(screen.getByText("Online")).toBeInTheDocument();
    expect(screen.getByText("Offline")).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Recheck backend health"));
    expect(onRefresh).toHaveBeenCalledTimes(1);
  });

  it("does not automatically trigger diagnoseWithAI when opening Dashboard or switching to AI Diagnosis tab", () => {
    const postSpy = vi.fn();
    render(<Dashboard state={{ ...BASE_SNAPSHOT, enableAIDiagnosis: true, aiState: { status: "idle" } }} postMessage={postSpy} />);

    fireEvent.click(screen.getByRole("button", { name: /AI Diagnosis/i }));
    expect(postSpy).not.toHaveBeenCalledWith({ type: "diagnoseWithAI" });
    fireEvent.click(screen.getByRole("button", { name: /Generate Diagnosis/i }));
    expect(postSpy).toHaveBeenCalledWith({ type: "diagnoseWithAI" });
  });
});

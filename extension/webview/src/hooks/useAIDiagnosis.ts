import {
  AIDiagnosisViewModel,
  DiagnosisFinding,
  ExtensionStateSnapshot,
  NormalizedAIFinding,
  WebviewToExtensionMessage,
} from "../types";

export function toRawDiagnosisFinding(item: NormalizedAIFinding): DiagnosisFinding {
  return {
    case_id: item.caseId,
    code: item.code,
    root_cause: item.rootCause,
    suggested_fix: item.suggestedFix,
    regression_test: item.regressionTest,
    path: item.path,
    source: item.source,
    line: item.line,
    symbol: item.symbol,
    field: item.field,
    evidence: item.evidence,
    code_example: item.codeExample,
  };
}

export function useAIDiagnosis(
  state: ExtensionStateSnapshot,
  postMessage: (msg: WebviewToExtensionMessage) => void,
) {
  const aiState = state.aiState;
  const result: AIDiagnosisViewModel | undefined = aiState.result;

  return {
    aiState,
    result,
    enableAIDiagnosis: state.enableAIDiagnosis,
    diagnoseWithAI: () => postMessage({ type: "diagnoseWithAI" }),
    cancelAI: () => postMessage({ type: "cancelAI" }),
    openAISettings: () => postMessage({ type: "openAISettings" }),
    previewFix: (finding: NormalizedAIFinding) =>
      postMessage({ type: "previewFix", finding: toRawDiagnosisFinding(finding) }),
    applyFix: (finding: NormalizedAIFinding) =>
      postMessage({ type: "applyFix", finding: toRawDiagnosisFinding(finding) }),
    copyTestSuggestion: (text: string) => postMessage({ type: "copyTestSuggestion", text }),
  };
}

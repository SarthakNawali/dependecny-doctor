import { GraphPanelProvider } from "../providers/webviewProvider";

export function runOpenGraphCommand(graphProvider: GraphPanelProvider): void {
  graphProvider.openOrReveal();
}

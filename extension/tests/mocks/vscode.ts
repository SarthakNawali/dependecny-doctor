import { vi } from "vitest";

export enum DiagnosticSeverity {
  Error = 0,
  Warning = 1,
  Information = 2,
  Hint = 3,
}

export enum StatusBarAlignment {
  Left = 1,
  Right = 2,
}

export enum ViewColumn {
  Active = -1,
  Beside = -2,
  One = 1,
}

export class EventEmitter<T> {
  private listeners: Array<(e: T) => void> = [];
  public readonly event = (listener: (e: T) => void) => {
    this.listeners.push(listener);
    return {
      dispose: () => {
        this.listeners = this.listeners.filter((l) => l !== listener);
      },
    };
  };
  public fire(data: T): void {
    for (const l of [...this.listeners]) {
      l(data);
    }
  }
  public dispose(): void {
    this.listeners = [];
  }
}

export class ThemeColor {
  constructor(public readonly id: string) {}
}

export class Position {
  constructor(public readonly line: number, public readonly character: number) {}
}

export class Range {
  constructor(
    public readonly start: Position | number,
    public readonly startCharOrEnd: Position | number,
    public readonly endLine?: number,
    public readonly endChar?: number,
  ) {}
}

export class Diagnostic {
  public source?: string;
  public code?: string | number;
  constructor(
    public readonly range: Range,
    public readonly message: string,
    public readonly severity: DiagnosticSeverity = DiagnosticSeverity.Warning,
  ) {}
}

export class CodeActionKind {
  static readonly QuickFix = new CodeActionKind("quickfix");
  constructor(public readonly value: string) {}
}

export class CodeAction {
  public command?: { command: string; title: string; arguments?: unknown[] };
  public diagnostics?: Diagnostic[];
  public isPreferred?: boolean;
  constructor(public readonly title: string, public readonly kind?: CodeActionKind) {}
}

export class Uri {
  constructor(
    public readonly scheme: string,
    public readonly authority: string,
    public readonly path: string,
    public readonly query: string,
    public readonly fsPath: string,
  ) {}

  static file(fsPath: string): Uri {
    return new Uri("file", "", fsPath.replace(/\\/g, "/"), "", fsPath);
  }

  static parse(value: string): Uri {
    try {
      const u = new URL(value);
      return new Uri(u.protocol.replace(":", ""), u.host, u.pathname, u.search.replace(/^\?/, ""), u.pathname);
    } catch {
      return new Uri("file", "", value, "", value);
    }
  }

  static joinPath(base: Uri, ...parts: string[]): Uri {
    const joined = [base.fsPath.replace(/[\\/]+$/, ""), ...parts].join("/");
    return Uri.file(joined);
  }

  toString(): string {
    return `${this.scheme}://${this.authority}${this.path}${this.query ? `?${this.query}` : ""}`;
  }
}

export const registeredCommands = new Map<string, (...args: unknown[]) => unknown>();

export const commands = {
  registerCommand: vi.fn((id: string, cb: (...args: unknown[]) => unknown) => {
    registeredCommands.set(id, cb);
    return { dispose: () => registeredCommands.delete(id) };
  }),
  executeCommand: vi.fn(async () => undefined),
};

export const languages = {
  createDiagnosticCollection: vi.fn((_name: string) => {
    const store = new Map<string, Diagnostic[]>();
    return {
      set: (uri: Uri, diags: Diagnostic[]) => store.set(uri.fsPath, diags),
      delete: (uri: Uri) => store.delete(uri.fsPath),
      clear: () => store.clear(),
      get: (uri: Uri) => store.get(uri.fsPath),
      forEach: (cb: (uri: Uri, diags: Diagnostic[]) => void) => {
        for (const [k, v] of store.entries()) {
          cb(Uri.file(k), v);
        }
      },
      dispose: () => store.clear(),
    };
  }),
  registerCodeActionsProvider: vi.fn(() => ({ dispose: vi.fn() })),
};

export const statusBarItemMock = {
  text: "",
  tooltip: "",
  command: "",
  backgroundColor: undefined as ThemeColor | undefined,
  show: vi.fn(),
  hide: vi.fn(),
  dispose: vi.fn(),
};

export const window = {
  createOutputChannel: vi.fn(() => ({
    appendLine: vi.fn(),
    show: vi.fn(),
    dispose: vi.fn(),
  })),
  createStatusBarItem: vi.fn(() => statusBarItemMock),
  registerUriHandler: vi.fn(() => ({ dispose: vi.fn() })),
  registerWebviewViewProvider: vi.fn(() => ({ dispose: vi.fn() })),
  createWebviewPanel: vi.fn(() => ({
    webview: {
      options: {},
      html: "",
      cspSource: "vscode-webview:",
      asWebviewUri: (u: Uri) => u,
      postMessage: vi.fn(),
      onDidReceiveMessage: vi.fn(() => ({ dispose: vi.fn() })),
    },
    onDidDispose: vi.fn(() => ({ dispose: vi.fn() })),
    reveal: vi.fn(),
    dispose: vi.fn(),
  })),
  showInformationMessage: vi.fn(async () => undefined),
  showWarningMessage: vi.fn(async () => undefined),
  showErrorMessage: vi.fn(async () => undefined),
  showTextDocument: vi.fn(async () => ({})),
};

export const workspace = {
  isTrusted: true,
  workspaceFolders: [] as Array<{ name: string; uri: Uri }>,
  textDocuments: [] as Array<{ isDirty: boolean; uri: Uri; save: () => Promise<boolean> }>,
  getConfiguration: vi.fn(() => ({
    get: <T>(_key: string, def: T): T => def,
  })),
  openTextDocument: vi.fn(async (arg: unknown) => ({
    uri: arg,
    lineAt: (n: number) => ({ text: `line ${n}` }),
  })),
  registerTextDocumentContentProvider: vi.fn(() => ({ dispose: vi.fn() })),
  applyEdit: vi.fn(async () => true),
  onDidSaveTextDocument: vi.fn(() => ({ dispose: vi.fn() })),
  onDidChangeWorkspaceFolders: vi.fn(() => ({ dispose: vi.fn() })),
  onDidChangeConfiguration: vi.fn(() => ({ dispose: vi.fn() })),
  onDidGrantWorkspaceTrust: vi.fn(() => ({ dispose: vi.fn() })),
};

export const env = {
  openExternal: vi.fn(async () => true),
  clipboard: {
    writeText: vi.fn(async () => undefined),
  },
};

export class WorkspaceEdit {
  public readonly replace = vi.fn();
}

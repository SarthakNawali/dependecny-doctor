/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        vscode: {
          bg: "var(--vscode-editor-background)",
          fg: "var(--vscode-editor-foreground)",
          sidebar: "var(--vscode-sideBar-background)",
          border: "var(--vscode-panel-border)",
          muted: "var(--vscode-descriptionForeground)",
          button: "var(--vscode-button-background)",
          buttonFg: "var(--vscode-button-foreground)",
          buttonHover: "var(--vscode-button-hoverBackground)",
          secondaryBtn: "var(--vscode-button-secondaryBackground)",
          secondaryBtnFg: "var(--vscode-button-secondaryForeground)",
          inputBg: "var(--vscode-input-background)",
          inputFg: "var(--vscode-input-foreground)",
          inputBorder: "var(--vscode-input-border)",
          focus: "var(--vscode-focusBorder)",
          badgeBg: "var(--vscode-badge-background)",
          badgeFg: "var(--vscode-badge-foreground)",
        },
      },
    },
  },
  plugins: [],
};

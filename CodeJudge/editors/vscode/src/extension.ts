const vscode = require("vscode");
const fs = require("node:fs");
const fsp = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const crypto = require("node:crypto");
const { spawn } = require("node:child_process");
const { StaleGate, parseReport, mapFinding, validateExecutable } = require("./protocol");

exports.activate = function activate(context: any): void {
    const collection = vscode.languages.createDiagnosticCollection("codejudge");
    const output = vscode.window.createOutputChannel("CodeJudge");
    const gate = new StaleGate();
    let activeChild: any;
    let runningDone: Promise<void> = Promise.resolve();
    let timer: any;
    let panel: any;
    let disposed = false;

    function cancel(): void {
        gate.invalidate();
        clearTimeout(timer);
        if (activeChild) activeChild.kill("SIGTERM");
        activeChild = undefined;
    }

    async function executable(setting: string): Promise<string> {
        validateExecutable(setting);
        const candidates = path.isAbsolute(setting) ? [setting] : setting.includes(path.sep) ? [] :
            (process.env.PATH || "").split(path.delimiter).filter(Boolean).map(p => path.join(p, setting));
        for (const candidate of candidates) {
            try {
                await fsp.access(candidate, fs.constants.X_OK);
                if ((await fsp.stat(candidate)).isFile()) return candidate;
            } catch (_) { /* Try the next PATH entry. */ }
        }
        throw new Error("CLI_NOT_FOUND: install athena-judge or configure its absolute executable path");
    }

    function invoke(binary: string, args: string[]): Promise<string> {
        return new Promise((resolve, reject) => {
            const child = spawn(binary, args, { shell: false, windowsHide: true, stdio: ["ignore", "pipe", "pipe"] });
            activeChild = child;
            let finished: () => void;
            runningDone = new Promise(resolveDone => { finished = resolveDone; });
            let stdout = "";
            let stderrBytes = 0;
            let failure: Error | undefined;
            const deadline = setTimeout(() => { failure = new Error("CLI_TIMEOUT"); child.kill("SIGKILL"); }, 15000);
            child.stdout.setEncoding("utf8");
            child.stdout.on("data", (data: string) => {
                if (Buffer.byteLength(stdout) + Buffer.byteLength(data) > 8 * 1024 * 1024) {
                    failure = new Error("CLI_OUTPUT_LIMIT"); child.kill("SIGKILL");
                } else stdout += data;
            });
            child.stderr.on("data", (data: Buffer) => {
                stderrBytes += data.length;
                if (stderrBytes > 65536) { failure = new Error("CLI_STDERR_LIMIT"); child.kill("SIGKILL"); }
            });
            child.on("error", (error: Error) => { clearTimeout(deadline); reject(new Error("CLI_START_FAILED")); });
            child.on("close", (code: number | null) => {
                finished();
                clearTimeout(deadline);
                if (activeChild === child) activeChild = undefined;
                if (failure) reject(failure);
                else if (code === null) reject(new Error("CANCELLED"));
                else if (![0, 1, 4].includes(code)) reject(new Error("CLI_FAILED (exit " + code + ")"));
                else resolve(stdout);
            });
        });
    }

    function showReport(report: any): void {
        if (!panel) {
            panel = vscode.window.createWebviewPanel("codejudge.report", "CodeJudge Evidence", vscode.ViewColumn.Beside, { enableScripts: true });
            panel.onDidDispose(() => { panel = undefined; });
        }
        const nonce = crypto.randomBytes(16).toString("hex");
        const data = JSON.stringify(report).replace(/</g, "\\u003c");
        panel.webview.html = `<!doctype html><html><head><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'nonce-${nonce}'"></head><body><h1>CodeJudge evidence</h1><p>Inferred complexity is conditional; passing finite tests is not a proof.</p><pre id="report"></pre><script nonce="${nonce}">document.getElementById('report').textContent=JSON.stringify(${data},null,2);</script></body></html>`;
    }

    async function run(document: any, command: string, reveal: boolean): Promise<void> {
        if (disposed || !vscode.workspace.isTrusted || !["python", "cpp"].includes(document.languageId)) return;
        cancel(); // One process across all documents; stale results never overwrite newer diagnostics.
        const token = gate.issue(document.uri.toString(), document.version);
        const config = vscode.workspace.getConfiguration("codejudge", document.uri);
        let directory: string | undefined;
        try {
            const binary = await executable(config.get("cliPath", "athena-judge"));
            if (!gate.accepts(token, document.uri.toString(), document.version) || disposed) return;
            directory = await fsp.mkdtemp(path.join(os.tmpdir(), "codejudge-editor-"));
            const snapshot = path.join(directory, document.languageId === "python" ? "source.py" : "source.cpp");
            const sourceText = document.getText();
            if (Buffer.byteLength(sourceText) > 262144) throw new Error("SOURCE_TOO_LARGE");
            await fsp.writeFile(snapshot, sourceText, { mode: 0o600 });
            const args = [command, snapshot, "--format", "json"];
            if (command === "test") {
                const setting = config.get("problemPath", "");
                if (!setting) throw new Error("PROBLEM_PATH_NOT_CONFIGURED");
                const folder = vscode.workspace.getWorkspaceFolder(document.uri);
                const problem = path.isAbsolute(setting) ? setting : folder ? path.resolve(folder.uri.fsPath, setting) : undefined;
                if (!problem) throw new Error("PROBLEM_PATH_REQUIRES_WORKSPACE");
                args.push("--problem", problem, "--authorize-execution");
            }
            if (!gate.accepts(token, document.uri.toString(), document.version) || disposed) return;
            await runningDone;
            if (!gate.accepts(token, document.uri.toString(), document.version) || disposed) return;
            const data = await invoke(binary, args);
            if (!gate.accepts(token, document.uri.toString(), document.version) || disposed) return;
            const report = parseReport(data);
            if (report.source_hash !== crypto.createHash("sha256").update(sourceText).digest("hex")) throw new Error("SOURCE_HASH_MISMATCH");
            const lines = sourceText.split(/\r?\n/);
            const diagnostics = report.findings.map((finding: any) => {
                const f = mapFinding(finding, lines);
                const diagnostic = new vscode.Diagnostic(new vscode.Range(f.start[0], f.start[1], f.end[0], f.end[1]), f.message,
                    { error: vscode.DiagnosticSeverity.Error, warning: vscode.DiagnosticSeverity.Warning, information: vscode.DiagnosticSeverity.Information }[f.severity]);
                diagnostic.source = "CodeJudge"; diagnostic.code = f.code;
                return diagnostic;
            });
            collection.set(document.uri, diagnostics);
            output.appendLine(JSON.stringify(report, null, 2));
            if (reveal) showReport(report);
        } catch (error: any) {
            if (gate.accepts(token, document.uri.toString(), document.version) && !disposed) {
                collection.delete(document.uri);
                output.appendLine(error.message);
                if (reveal) vscode.window.showErrorMessage("CodeJudge: " + error.message);
            }
        } finally {
            if (directory) await fsp.rm(directory, { recursive: true, force: true });
        }
    }

    function current(command: string): void {
        if (!vscode.workspace.isTrusted) { vscode.window.showWarningMessage("CodeJudge requires a trusted workspace."); return; }
        const editor = vscode.window.activeTextEditor;
        if (editor) void run(editor.document, command, true);
    }
    context.subscriptions.push(collection, output,
        vscode.commands.registerCommand("codejudge.analyze", () => current("analyze")),
        vscode.commands.registerCommand("codejudge.runJudge", () => current("test")),
        vscode.workspace.onDidChangeTextDocument((event: any) => {
            collection.delete(event.document.uri);
            cancel();
            if (vscode.window.activeTextEditor?.document !== event.document || !vscode.workspace.isTrusted) return;
            const delay = Math.min(3000, Math.max(100, vscode.workspace.getConfiguration("codejudge").get("debounceMs", 400)));
            timer = setTimeout(() => void run(event.document, "analyze", false), delay);
        }),
        vscode.workspace.onDidCloseTextDocument((document: any) => { collection.delete(document.uri); cancel(); }),
        { dispose: () => { disposed = true; cancel(); if (panel) panel.dispose(); } });
};

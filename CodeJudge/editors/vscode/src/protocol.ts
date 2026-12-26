// Pure protocol helpers: also tested directly with Node's TypeScript stripping.
type Token = { generation: number; uri: string; version: number };

class StaleGate {
    generation = 0;
    issue(uri: string, version: number): Token {
        return { generation: ++this.generation, uri, version };
    }
    invalidate(): void { ++this.generation; }
    accepts(token: Token, uri: string, version: number): boolean {
        return token.generation === this.generation && token.uri === uri && token.version === version;
    }
}

function parseReport(text: string): any {
    if (Buffer.byteLength(text, "utf8") > 8 * 1024 * 1024) throw new Error("REPORT_TOO_LARGE");
    const value = JSON.parse(text);
    if (!value || value.schema_version !== "1.0.0" || !["completed", "failed", "inconclusive", "infrastructure_error"].includes(value.status)
        || !Array.isArray(value.findings) || value.findings.length > 2000
        || !Array.isArray(value.complexity_claims) || !Array.isArray(value.limitations)
        || !/^[a-f0-9]{64}$/.test(value.source_hash || "")) throw new Error("REPORT_SCHEMA_MISMATCH");
    for (const finding of value.findings) {
        const range = finding.range;
        if (!range || !["error", "warning", "information"].includes(finding.severity)
            || typeof finding.message !== "string" || finding.message.length > 16384
            || typeof finding.rule_id !== "string"
            || ![range.start_line, range.start_column, range.end_line, range.end_column].every(n => Number.isInteger(n) && n >= 0)
            || range.end_line < range.start_line || range.end_line === range.start_line && range.end_column < range.start_column)
            throw new Error("REPORT_FINDING_INVALID");
    }
    return value;
}

function mapFinding(finding: any, lines?: string[]): any {
    const column = (line: number, codepoints: number): number => lines ? [...(lines[line] || "")].slice(0, codepoints).join("").length : codepoints;
    return { start: [finding.range.start_line, column(finding.range.start_line, finding.range.start_column)],
        end: [finding.range.end_line, column(finding.range.end_line, finding.range.end_column)], message: finding.message,
        severity: finding.severity, code: finding.rule_id };
}

function validateExecutable(setting: string): string {
    if (!setting || setting.length > 4096 || /[\r\n\0]/.test(setting) || /\.(cmd|bat|ps1)$/i.test(setting))
        throw new Error("INVALID_CLI_PATH");
    return setting;
}

module.exports = { StaleGate, parseReport, mapFinding, validateExecutable };

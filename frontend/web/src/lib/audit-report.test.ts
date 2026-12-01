import { describe, expect, it } from "vitest";
import {
  buildAuditReportCsv,
  buildAuditReportSnapshot,
  calledProgramReports,
  csvCell,
  findingsFromReview,
  ruleNotesFromDrafts,
} from "./audit-report";
import type { VerifyResponse } from "@/types/api";
const verification: VerifyResponse = {
  project_id: "1",
  run_id: "3",
  passed: true,
  status: "verified",
  note: "",
  files: [
    {
      source_name: "MAIN.cbl",
      python_name: "MAIN.py",
      equivalent: true,
      cobol_stdout: "hello\r\nworld\r\n",
      python_stdout: "hello\nworld\n",
      error: null,
      diff: "",
    },
  ],
};
describe("audit report", () => {
  it("quotes commas and quotes, and neutralizes spreadsheet formulas", () => {
    expect(csvCell('one,"two"')).toBe('"one,""two"""');
    expect(csvCell("=2+2")).toBe('"\'=2+2"');
    expect(csvCell(" @SUM(A1)")).toBe('"\' @SUM(A1)"');
  });
  it("includes a BOM, CRLF rows, program status and output lines", () => {
    const csv = buildAuditReportCsv(verification);
    expect(csv).toContain("\uFEFFprogram,status,error,line,cobol,python\r\n");
    expect(csv).toContain("MAIN.cbl,verified,,2,world,world");
  });
  it("records programs with no output and error", () => {
    const csv = buildAuditReportCsv({
      ...verification,
      status: "not_verified",
      files: [
        {
          ...verification.files[0],
          cobol_stdout: "",
          python_stdout: "",
          error: "Runner off",
        },
      ],
    });
    expect(csv).toContain("MAIN.cbl,not_verified,Runner off,,,");
  });
  it("keeps output rows and lists rule notes and AI findings after them", () => {
    const csv = buildAuditReportCsv(
      verification,
      [],
      [{ program: "MAIN.cbl", note: "Line 12: OPEN INPUT" }],
      [
        {
          file: "MAIN.cbl",
          lines: "COBOL 9",
          note: "DISPLAY prints.",
          decision: "supported",
          suggestion: "",
        },
        {
          file: "MAIN.cbl",
          lines: "COBOL 36",
          note: "Check the file.",
          decision: "declined",
          suggestion: "accounts = open_input()",
        },
      ],
    );
    expect(csv).toContain("\uFEFFprogram,status,error,line,cobol,python\r\n");
    expect(csv).toContain("MAIN.cbl,verified,,1,hello,hello");
    expect(csv).toContain(
      "\r\n\r\nsection,program,lines,note,decision,suggestion\r\nrule note,MAIN.cbl,,Line 12: OPEN INPUT,,\r\nai finding,MAIN.cbl,COBOL 9,DISPLAY prints.,supported,\r\nai approval,MAIN.cbl,COBOL 36,Check the file.,declined,accounts = open_input()\r\n",
    );
  });
  it("leaves the AI section empty when the project has no review", () => {
    const csv = buildAuditReportCsv(
      verification,
      [],
      [{ program: "MAIN.cbl", note: "Line 4: STOP RUN" }],
    );
    expect(csv).toContain("section,program,lines,note,decision,suggestion");
    expect(csv).toContain("rule note,MAIN.cbl,,Line 4: STOP RUN,");
    expect(csv).not.toContain("ai finding,");
    expect(csv).not.toContain("ai approval,");
  });
  it("reads converter notes and marks saved AI findings open", () => {
    expect(
      ruleNotesFromDrafts([
        { source_name: "MAIN.cbl", notes: ["Line 4: STOP RUN"] },
      ]),
    ).toEqual([{ program: "MAIN.cbl", note: "Line 4: STOP RUN" }]);
    expect(
      findingsFromReview({
        project_id: "1",
        run_id: "4",
        status: "concerns",
        model: "gemini-3.5-flash-lite",
        provider: "gemini",
        routing_note: "",
        files: [
          {
            source_name: "MAIN.cbl",
            python_name: "MAIN.py",
            matches: [
              {
                cobol_lines: [9],
                python_lines: [3],
                detail: "DISPLAY prints.",
              },
            ],
            concerns: [
              { cobol_lines: [12], python_lines: [], detail: "OPEN stays." },
            ],
          },
        ],
      }),
    ).toEqual([
      {
        file: "MAIN.cbl",
        lines: "COBOL 9; Python 3",
        note: "DISPLAY prints.",
        decision: "supported",
        suggestion: "",
      },
      {
        file: "MAIN.cbl",
        lines: "COBOL 12",
        note: "OPEN stays.",
        decision: "no replacement",
        suggestion: "",
      },
    ]);
    expect(findingsFromReview(null)).toEqual([]);
    const review = {
      project_id: "1",
      run_id: "4",
      status: "concerns" as const,
      model: "gemini-3.5-flash-lite",
      provider: "gemini",
      routing_note: "",
      files: [
        {
          source_name: "MAIN.cbl",
          python_name: "MAIN.py",
          matches: [],
          concerns: [
            {
              cobol_lines: [12],
              python_lines: [4],
              detail: "OPEN stays.",
              suggestion: "keep_open()",
            },
            {
              cobol_lines: [20],
              python_lines: [8],
              detail: "Fee is kept.",
              suggestion: "fee = amount",
            },
          ],
        },
      ],
    };
    expect(
      findingsFromReview(review, [
        {
          python_name: "MAIN.py",
          python_lines: [4],
          decision: "decline",
        },
        {
          python_name: "MAIN.py",
          python_lines: [8],
          decision: "approve",
        },
      ]).map((finding) => finding.decision),
    ).toEqual(["declined", "approved"]);
  });
  it("deduplicates called programs and omits them when not compared", () => {
    const links = [
      { source: "MAIN.cbl:START", target: "SUB.cbl", kind: "call", line: 3 },
    ];
    expect(calledProgramReports(verification, [...links, ...links])).toEqual([
      { program: "SUB.cbl", caller: "MAIN" },
    ]);
    expect(
      calledProgramReports({ ...verification, status: "not_verified" }, links),
    ).toEqual([]);
  });
  it("writes a readable snapshot without a verification result", () => {
    const text = buildAuditReportSnapshot(
      null,
      [],
      [{ program: "MAIN.cbl", note: "Line 4: STOP RUN" }],
      [
        {
          file: "MAIN.cbl",
          lines: "COBOL 8; Python 4",
          note: "Fee is kept.",
          decision: "approved",
          suggestion: "fee = amount",
        },
      ],
    );
    expect(text).toContain("Audit report");
    expect(text).toContain(
      "Run verification again to include the COBOL and Python output.",
    );
    expect(text).toContain("MAIN.cbl: Line 4: STOP RUN");
    expect(text).toContain(
      "Approved: This suggestion was applied to the Python.",
    );
    expect(text).toContain("[Approved] COBOL 8; Python 4");
    expect(text).toContain("Suggested Python:\nfee = amount");
    expect(text).not.toContain("program,status,error");
  });
  it("lists every comparison line", () => {
    const text = buildAuditReportSnapshot(verification, [], [], []);
    expect(text).toContain("1. Match\n   COBOL: hello\n   Python: hello");
    expect(text).toContain("2. Match\n   COBOL: world\n   Python: world");
  });
});

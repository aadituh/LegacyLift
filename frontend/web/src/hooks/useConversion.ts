"use client";
import { useRef } from "react";
import * as api from "@/lib/api/projects";
import { downloadFile } from "@/lib/api/client";
import { saveBlob, saveText } from "@/lib/download";
import { buildAuditReportPdf } from "@/lib/audit-report-pdf";
import {
  buildAuditReportCsv,
  buildAuditReportSnapshot,
  calledProgramReports,
  findingsFromReview,
  ruleNotesFromDrafts,
} from "@/lib/audit-report";
import { useWorkspace } from "./useWorkspace";
import { readModelSelection } from "@/lib/model-selection";
import { writeStored } from "@/lib/storage";
import { pythonMap, sameLines, savedPython } from "@/lib/saved-python";
import { upsertDecision } from "@/lib/review-decisions";
import type { ReviewDecision } from "@/types/api";
export function useConversion() {
  const { state, setState, activeId, lock, revision } = useWorkspace();
  const decisionsRef = useRef(state.decisions);
  const reviewRef = useRef(state.review);
  decisionsRef.current = state.decisions;
  reviewRef.current = state.review;
  async function execute(
    kind: string,
    work: (id: string, version: number) => Promise<void>,
  ): Promise<boolean> {
    if (lock.current) return false;
    if (!state.ready || !state.project) {
      setState((s) => ({
        ...s,
        error: !state.ready
          ? "Backend is offline. Check the API connection, then try again."
          : "Create a project first.",
      }));
      return false;
    }
    const id = state.project.id;
    const version = revision.current;
    lock.current = true;
    setState((s) => ({ ...s, busy: kind, error: "" }));
    try {
      await work(id, version);
      return activeId.current === id && revision.current === version;
    } catch (e) {
      if (activeId.current === id && revision.current === version)
        setState((s) => ({ ...s, error: (e as Error).message }));
      return false;
    } finally {
      lock.current = false;
      setState((s) => ({ ...s, busy: "" }));
    }
  }
  const convert = () =>
    execute("converting", async (id, version) => {
      if (!state.project?.files.some((f) => f.kind === "program"))
        throw new Error(
          "Upload a COBOL program before converting this project.",
        );
      decisionsRef.current = [];
      reviewRef.current = null;
      setState((s) => ({
        ...s,
        results: [],
        originalPython: {},
        acceptedPython: {},
        decisions: [],
        runId: "",
        verification: null,
        review: null,
      }));
      const result = await api.convertProject(id);
      writeStored(`legacylift-dirty-project:${id}`, "");
      if (activeId.current !== id || revision.current !== version) return;
      setState((s) => ({
        ...s,
        results: result.files,
        originalPython: pythonMap(result.files),
        acceptedPython: pythonMap(result.files),
        decisions: [],
        runId: result.run_id,
        selectedIndex: 0,
        busy: "verifying",
        status: `Converted ${result.files.length} program(s). Comparing COBOL and Python outputs.`,
      }));
      const verification = await api.verifyProject(id);
      if (activeId.current === id && revision.current === version)
        setState((s) => ({
          ...s,
          verification,
          status:
            verification.status === "not_verified"
              ? "Conversion saved. Verification is unavailable; you can review and download your Python draft."
              : verification.note || "Verification complete.",
        }));
    }).then(() => undefined);
  const verify = () =>
    execute("verifying", async (id, version) => {
      const verification = await api.verifyProject(id);
      if (activeId.current === id && revision.current === version)
        setState((s) => ({
          ...s,
          verification,
          status:
            verification.status === "not_verified"
              ? "Verification is unavailable. Your saved Python draft is ready for review."
              : verification.note,
        }));
    }).then(() => undefined);
  const review = () =>
    execute("reviewing", async (id, version) => {
      const review = await api.reviewProject(id, readModelSelection());
      if (activeId.current === id && revision.current === version) {
        reviewRef.current = review;
        setState((s) => ({
          ...s,
          review,
          status: `AI review ${review.status === "clear" ? "found no concerns" : `found ${review.files.reduce((n, f) => n + (f.concerns ?? []).length, 0)} concern(s)`}.`,
        }));
      }
    }).then(() => undefined);
  const decideSuggestion = (
    pythonName: string,
    lines: number[],
    decision: ReviewDecision["decision"],
  ) => {
    const alreadyRecorded = decisionsRef.current.some(
      (item) =>
        item.python_name === pythonName &&
        sameLines(item.python_lines, lines) &&
        item.decision === decision,
    );
    if (alreadyRecorded) return Promise.resolve(false);
    return execute("deciding", async (id, version) => {
      const next = upsertDecision(
        decisionsRef.current,
        reviewRef.current,
        pythonName,
        lines,
        decision,
      );
      const run = await api.decideReview(id, next);
      if (activeId.current !== id || revision.current !== version) return;
      const files = run.files ?? [];
      const recorded = run.decisions ?? [];
      decisionsRef.current = recorded;
      setState((s) => ({
        ...s,
        results: files,
        acceptedPython: pythonMap(files),
        decisions: recorded,
        verification: null,
        status:
          decision === "approve"
            ? `Approved the suggestion in ${pythonName}.`
            : `Declined the suggestion in ${pythonName}. The rule-based lines stay.`,
      }));
    });
  };
  const restoreDraft = (pythonName: string) =>
    execute("restoring", async (id, version) => {
      const kept = decisionsRef.current
        .filter((item) => item.python_name !== pythonName)
        .map(({ python_name, python_lines, decision }) => ({
          python_name,
          python_lines,
          decision,
        }));
      let run = await api.restoreReview(id);
      if (kept.length) run = await api.decideReview(id, kept);
      if (activeId.current !== id || revision.current !== version) return;
      const files = run.files ?? [];
      const recorded = run.decisions ?? [];
      decisionsRef.current = recorded;
      setState((s) => ({
        ...s,
        results: files,
        acceptedPython: pythonMap(files),
        decisions: recorded,
        verification: null,
        status: `Restored the rule-based draft for ${pythonName}.`,
      }));
    }).then(() => undefined);
  const restoreAllDrafts = () =>
    execute("restoring", async (id, version) => {
      const run = await api.restoreReview(id);
      if (activeId.current !== id || revision.current !== version) return;
      const files = run.files ?? [];
      const recorded = run.decisions ?? [];
      decisionsRef.current = recorded;
      setState((s) => ({
        ...s,
        results: files,
        originalPython: pythonMap(files),
        acceptedPython: pythonMap(files),
        decisions: recorded,
        verification: null,
        status: "Restored the rule-based drafts for every file.",
      }));
    }).then(() => undefined);
  const editPython = (text: string) =>
    setState((s) => ({
      ...s,
      results: s.results.map((f, i) =>
        i === s.selectedIndex ? { ...f, python: text } : f,
      ),
    }));
  const revertPython = () =>
    setState((s) => {
      const current = s.results[s.selectedIndex];
      if (!current) return s;
      const saved = savedPython(
        s.acceptedPython,
        s.originalPython,
        current.python_name,
      );
      if (typeof saved !== "string") return s;
      return {
        ...s,
        results: s.results.map((f, i) =>
          i === s.selectedIndex ? { ...f, python: saved } : f,
        ),
        status: `Restored ${current.python_name} to the saved Python.`,
      };
    });
  const select = (selectedIndex: number) =>
    setState((s) => ({ ...s, selectedIndex }));
  async function downloadPython(index: number) {
    try {
      const file = state.results[index];
      if (!file) throw new Error("Convert the files again before downloading.");
      if (typeof file.python === "string")
        saveText(file.python, file.python_name, "text/x-python;charset=utf-8");
      else if (state.project && state.runId)
        await downloadFile(
          api.runFilePath(state.project.id, state.runId, file.python_name),
          file.python_name,
        );
      else
        throw new Error(
          "Convert the files again before downloading. This copy is not on the API.",
        );
    } catch (e) {
      setState((s) => ({ ...s, error: (e as Error).message }));
    }
  }
  function downloadReport() {
    if (state.verification)
      saveText(
        buildAuditReportCsv(
          state.verification,
          calledProgramReports(
            state.verification,
            state.analysis?.dependencies,
          ),
          ruleNotesFromDrafts(state.results),
          findingsFromReview(state.review, state.decisions),
        ),
        "audit-report.csv",
        "text/csv;charset=utf-8",
      );
  }
  function downloadReportSnapshot() {
    const notes = ruleNotesFromDrafts(state.results);
    const findings = findingsFromReview(state.review, state.decisions);
    if (!state.verification && !notes.length && !findings.length) return;
    saveBlob(
      buildAuditReportPdf(
        buildAuditReportSnapshot(
          state.verification,
          calledProgramReports(
            state.verification,
            state.analysis?.dependencies,
          ),
          notes,
          findings,
        ),
      ),
      "audit-report.pdf",
    );
  }
  return {
    ...state,
    convert,
    verify,
    reviewProject: review,
    decideSuggestion,
    restoreDraft,
    restoreAllDrafts,
    editPython,
    revertPython,
    select,
    downloadPython,
    downloadReport,
    downloadReportSnapshot,
    edited: state.results.some(
      (f) =>
        f.python !==
        savedPython(state.acceptedPython, state.originalPython, f.python_name),
    ),
    selectedEdited: Boolean(
      state.results[state.selectedIndex] &&
      state.results[state.selectedIndex].python !==
        savedPython(
          state.acceptedPython,
          state.originalPython,
          state.results[state.selectedIndex].python_name,
        ),
    ),
  };
}

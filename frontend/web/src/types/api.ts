import type { GroqUsage } from "@/lib/api/providers";
import type { components } from "./api-schema";
export type UserResponse = components["schemas"]["UserResponse"];
export type LoginResponse = components["schemas"]["LoginResponse"];
export type RegisterRequest = components["schemas"]["RegisterRequest"];
export type ProjectResponse = components["schemas"]["ProjectResponse"];
export type ProjectSummary = components["schemas"]["ProjectSummary"];
export type ProjectListResponse = components["schemas"]["ProjectListResponse"];
export type UploadResponse = components["schemas"]["UploadResponse"];
export type SourceFile = components["schemas"]["SourceFile"];
export type ConvertFilesResponse =
  components["schemas"]["ConvertFilesResponse"];
export type ConvertResponse = components["schemas"]["ConvertResponse"];
export type ConvertedFile = components["schemas"]["ConvertedFile"];
export type ConvertedProjectFile =
  components["schemas"]["ConvertedProjectFile"];
export type AnalyzeResponse = components["schemas"]["AnalyzeResponse"];
export type DependencyLink = components["schemas"]["DependencyLink"];
export type UnresolvedDependency =
  components["schemas"]["UnresolvedDependency"];
export type ProgramSummary = components["schemas"]["ProgramSummary"];
export type VerifyResponse = components["schemas"]["VerifyResponse"];
export type FileEquivalenceResponse =
  components["schemas"]["FileEquivalenceResponse"];
export type AIReviewResponse = components["schemas"]["AIReviewResponse"] & {
  provider?: string;
  routing_note?: string;
  groq_usage?: GroqUsage | null;
};
export type FileReview = components["schemas"]["FileReview"];
export type RunsResponse = components["schemas"]["RunsResponse"];
export type RunSummary = components["schemas"]["RunSummary"];
export type Run = components["schemas"]["Run"];
export type DescribeResponse = components["schemas"]["DescribeResponse"];
export type AnalyzedField = components["schemas"]["AnalyzedField"];
export type AnalyzedParagraph = components["schemas"]["AnalyzedParagraph"];
export type LineFinding = components["schemas"]["LineFinding"];
export type ReviewDecision = components["schemas"]["ReviewDecision"];
export type EquivalenceCheck = components["schemas"]["EquivalenceCheck"];
export type RunKind = components["schemas"]["RunKind"];
export type RunStatus = components["schemas"]["RunStatus"];
export type FileKind = components["schemas"]["FileKind"];
export type CreateProjectRequest =
  components["schemas"]["CreateProjectRequest"];
export type LoginRequest = components["schemas"]["LoginRequest"];

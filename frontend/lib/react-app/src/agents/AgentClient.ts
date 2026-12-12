export interface AgentQuestion {
  questionId: string;
  title: string;
  description: string;
  topics: string[];
  difficulty: "easy" | "medium" | "hard";
  starterCode: Record<string, string>;
}
export interface ExecutionResult {
  passed: number;
  total: number;
  executionTime: number;
  memoryKb: number;
  status: string;
}
export interface Hint { text: string; level: number; requestId?: string }
export interface QuestionState {
  hintLevel: number;
  hints: Hint[];
  code?: string;
  language?: string;
  result?: ExecutionResult;
  submissionId?: string;
  submissionRequestId?: string;
  queued?: boolean;
  codeOutput: string;
}
export interface AssessmentState {
  assessmentId: string;
  status: string;
  numberOfQuestions: number;
  served: string[];
  question: AgentQuestion | null;
  results: { questionId: string; title: string; result?: ExecutionResult }[];
}

export class AgentClient {
  constructor(private base: string, private token: () => string | undefined,
              private fetcher: typeof fetch = fetch) {
    this.base = base.replace(/\/$/, "");
  }

  async request<T>(path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
    const controller = new AbortController();
    const abort = () => controller.abort();
    if (signal?.aborted) abort();
    signal?.addEventListener("abort", abort, { once: true });
    const timer = setTimeout(abort, 120000);
    try {
      const token = this.token();
      const response = await this.fetcher(this.base + path, {
        method: body === undefined ? "GET" : "POST",
        headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
        body: body === undefined ? undefined : JSON.stringify(body), signal: controller.signal,
      });
      if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(typeof error.detail === "string" ? error.detail : `Request failed (${response.status})`);
      }
      return await response.json() as T;
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener("abort", abort);
    }
  }

  create(topics: string[], difficulties: string[], goals: string, numberOfQuestions: number) {
    return this.request<{ assessmentId: string }>("/assessments", { topics, difficulties, goals, numberOfQuestions });
  }
  assessment(id: string, signal?: AbortSignal) {
    return this.request<AssessmentState>(`/assessments/${encodeURIComponent(id)}`, undefined, signal);
  }
  next(id: string) { return this.request<AgentQuestion>(`/assessments/${encodeURIComponent(id)}/next`, {}); }
  complete(id: string) { return this.request(`/assessments/${encodeURIComponent(id)}/complete`, {}); }
  questionPath(id: string, question: string) {
    return `/assessments/${encodeURIComponent(id)}/questions/${encodeURIComponent(question)}`;
  }
  context(id: string, question: string, signal?: AbortSignal) {
    return this.request<QuestionState>(this.questionPath(id, question), undefined, signal);
  }
  hint(id: string, question: string, prompt: string, requestId: string, signal?: AbortSignal) {
    return this.request<Hint>(this.questionPath(id, question) + "/hints", { prompt, requestId }, signal);
  }
  submit(id: string, question: string, code: string, language: string, requestId: string, signal?: AbortSignal) {
    return this.request<{ submissionId: string; status: string }>(this.questionPath(id, question) + "/submissions",
      { code, language, requestId }, signal);
  }
  async waitForResult(id: string, question: string, submissionId: string, signal: AbortSignal) {
    const deadline = Date.now() + 120000;
    while (Date.now() < deadline) {
      if (signal.aborted) throw new DOMException("Request cancelled", "AbortError");
      const state = await this.request<{ status: string; result?: ExecutionResult; codeOutput: string }>(
        this.questionPath(id, question) + `/submissions/${encodeURIComponent(submissionId)}`, undefined, signal);
      if (state.status === "complete") return state;
      await new Promise<void>((resolve, reject) => {
        const abort = () => { clearTimeout(timer); reject(new DOMException("Request cancelled", "AbortError")); };
        const timer = setTimeout(() => { signal.removeEventListener("abort", abort); resolve(); }, 1000);
        signal.addEventListener("abort", abort, { once: true });
        if (signal.aborted) abort();
      });
    }
    throw new Error("Execution is still pending. Retry to check the same submission.");
  }
}

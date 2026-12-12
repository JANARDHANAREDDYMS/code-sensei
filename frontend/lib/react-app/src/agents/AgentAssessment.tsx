import { useEffect, useRef, useState } from "react";
import { Alert, Badge, Button, Group, Stack, Tabs, Text } from "@mantine/core";
import Editor from "@monaco-editor/react";
import { AgentClient, type AgentQuestion, type ExecutionResult } from "./AgentClient";
import QuestionInfo from "../pages/Assessment/components/QuestionInfo";
import ChatBot from "../pages/Assessment/components/ChatBot";
import CodeOutput from "../pages/Assessment/components/CodeOutput";
import type { MessageType } from "../common/CustomTypes";

interface Props {
  api: AgentClient; assessmentId: string; question: AgentQuestion;
  onNext: () => Promise<void>; finish: boolean;
}

export default function AgentAssessment({ api, assessmentId, question, onNext, finish }: Props) {
  const [language, setLanguage] = useState(Object.keys(question.starterCode)[0] || "python");
  const [code, setCode] = useState(question.starterCode[language] || "");
  const [messages, setMessages] = useState<MessageType[]>([]);
  const [prompt, setPrompt] = useState("");
  const [level, setLevel] = useState(0);
  const [output, setOutput] = useState("Output will appear here");
  const [result, setResult] = useState<ExecutionResult>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<"hint" | "execute" | "next" | "load" | null>("load");
  const controller = useRef(new AbortController());
  const hintRequest = useRef<{ prompt: string; id: string } | null>(null);
  const execution = useRef<{ code: string; language: string; requestId: string; submissionId?: string } | null>(null);
  const questionId = question.questionId;

  useEffect(() => {
    controller.current = new AbortController();
    const signal = controller.current.signal;
    api.context(assessmentId, questionId, signal).then(state => {
      if (signal.aborted) return;
      setLevel(state.hintLevel);
      setMessages(state.hints.map(h => ({ sender: "bot", text: h.text, level: h.level })));
      if (state.code !== undefined) setCode(state.code);
      if (state.language) setLanguage(state.language);
      setResult(state.result);
      if (state.codeOutput) setOutput(state.codeOutput);
      if (state.submissionId && !state.result) {
        execution.current = { code: state.code || "", language: state.language || "python", requestId: state.submissionRequestId || crypto.randomUUID(), submissionId: state.queued ? state.submissionId : undefined };
        setError("A submission is still running. Select Submit to check its result.");
      }
    }).catch(e => { if (!signal.aborted) setError(e.message); })
      .finally(() => { if (!signal.aborted) setBusy(null); });
    return () => controller.current.abort();
  }, [api, assessmentId, questionId]);

  const sendHint = async () => {
    if (busy || !prompt.trim()) return;
    const text = prompt.trim();
    const retry = hintRequest.current?.prompt === text;
    if (!retry) {
      hintRequest.current = { prompt: text, id: crypto.randomUUID() };
      setMessages(current => [...current, { sender: "user", text }]);
    }
    setBusy("hint"); setError("");
    try {
      const hint = await api.hint(assessmentId, questionId, text, hintRequest.current!.id, controller.current.signal);
      if (controller.current.signal.aborted) return;
      setMessages(current => [...current, { sender: "bot", text: hint.text, level: hint.level }]);
      setLevel(hint.level); setPrompt(""); hintRequest.current = null;
    } catch (e) {
      if (!controller.current.signal.aborted) setError((e as Error).message);
    } finally { if (!controller.current.signal.aborted) setBusy(null); }
  };

  const execute = async () => {
    if (busy) return;
    setBusy("execute"); setError("");
    if (!execution.current || execution.current.code !== code || execution.current.language !== language) {
      execution.current = { code, language, requestId: crypto.randomUUID() };
    }
    const job = execution.current;
    try {
      if (!job.submissionId) {
        const submitted = await api.submit(assessmentId, questionId, job.code, job.language, job.requestId, controller.current.signal);
        job.submissionId = submitted.submissionId;
      }
      setOutput("Running test cases…");
      const completed = await api.waitForResult(assessmentId, questionId, job.submissionId, controller.current.signal);
      if (controller.current.signal.aborted) return;
      setResult(completed.result); setOutput(completed.codeOutput); execution.current = null;
    } catch (e) {
      if (!controller.current.signal.aborted) setError((e as Error).message);
    } finally { if (!controller.current.signal.aborted) setBusy(null); }
  };

  return <Stack gap="md">
    {error && <Alert color="red" title="Request could not finish">{error}</Alert>}
    <QuestionInfo title={question.title} description={question.description} topic={question.topics} difficulty={question.difficulty} />
    <Group justify="space-between">
      <Group>{Object.keys(question.starterCode).map(value => <Button key={value} size="xs" disabled={!!busy}
        variant={value === language ? "filled" : "light"} onClick={() => { setLanguage(value); setCode(question.starterCode[value]); }}>{value}</Button>)}</Group>
      <Group><Button loading={busy === "execute"} disabled={!!busy && busy !== "execute"} onClick={execute}>Submit</Button>
        <Button disabled={!!busy} loading={busy === "next"} onClick={async () => {
          setBusy("next"); setError("");
          try { await onNext(); } catch (e) { setError((e as Error).message); }
          finally { if (!controller.current.signal.aborted) setBusy(null); }
        }}>{finish ? "Finish assessment" : "Next"}</Button></Group>
    </Group>
    <Editor height="340px" language={language} theme="vs-dark" value={code}
      onChange={value => setCode(value || "")} options={{ readOnly: !!busy, minimap: { enabled: false } }} />
    <Tabs defaultValue="chat"><Tabs.List grow>
      <Tabs.Tab value="output">Code Output</Tabs.Tab><Tabs.Tab value="chat">Chat Bot</Tabs.Tab><Tabs.Tab value="attempt">Latest Attempt</Tabs.Tab>
    </Tabs.List>
      <Tabs.Panel value="output" pt="md"><CodeOutput codeOutput={output} /></Tabs.Panel>
      <Tabs.Panel value="chat" pt="md"><Group justify="flex-end" mb="xs"><Badge variant="light">Hint level {level} of 3</Badge></Group>
        <ChatBot messages={messages} userMessage={prompt} setUserMessage={setPrompt} handleSend={sendHint} disabled={!!busy} sending={busy === "hint"} />
      </Tabs.Panel>
      <Tabs.Panel value="attempt" pt="md">{result ? <Text>Tests passed: {result.passed}/{result.total} · Execution: {(result.executionTime * 1000).toFixed(2)} ms · Memory: {result.memoryKb.toFixed(0)} KB</Text> : <Text c="dimmed">Submit code to see execution metrics.</Text>}</Tabs.Panel>
    </Tabs>
  </Stack>;
}

import { useEffect, useMemo, useRef, useState } from "react";
import { Alert, AppShell, Burger, Button, Card, Container, Group, Loader, Stack, Text, Title } from "@mantine/core";
import { useDisclosure } from "@mantine/hooks";
import { useAuth } from "react-oidc-context";
import LoginPage from "../pages/LogIn/Login";
import NewAssessment from "../pages/NewAssessment/NewAssessent";
import type { Configuration } from "../common/CustomTypes";
import { AgentClient, type AssessmentState } from "./AgentClient";
import AgentAssessment from "./AgentAssessment";

export default function AgentApp({ agentURL }: { agentURL: string }) {
  const auth = useAuth();
  const token = useRef(auth.user?.id_token);
  token.current = auth.user?.id_token;
  const api = useMemo(() => new AgentClient(agentURL, () => token.current), [agentURL]);
  const identity = auth.user?.profile.sub;
  const storageKey = `codesensei-agent:${agentURL}:${identity || ""}`;
  const [opened, { toggle }] = useDisclosure(true);
  const [page, setPage] = useState("dashboard");
  const [assessment, setAssessment] = useState<AssessmentState | null>(null);
  const [startingId, setStartingId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    setAssessment(null); setStartingId(""); setError(""); setBusy(false);
    const id = identity && localStorage.getItem(storageKey);
    if (id) {
      setBusy(true);
      api.assessment(id, controller.signal).then(state => {
        if (controller.signal.aborted) return;
        setAssessment(state);
        setStartingId(state.status === "ongoing" ? id : "");
      }).catch(e => { if (!controller.signal.aborted) setError(e.message); })
        .finally(() => { if (!controller.signal.aborted) setBusy(false); });
    }
    return () => controller.abort();
  }, [api, identity, storageKey]);

  const refresh = async (id: string) => {
    const state = await api.assessment(id);
    setAssessment(state);
    localStorage.setItem(storageKey, id);
    return state;
  };

  const selectQuestion = async (id: string) => {
    setBusy(true); setError("");
    try {
      const snapshot = await api.assessment(id);
      const knownCount = assessment?.assessmentId === id ? assessment.served.length : 0;
      if (snapshot.served.length <= knownCount || !snapshot.question) await api.next(id);
      await refresh(id);
      setPage("assessment");
    } catch (e) { setError((e as Error).message); throw e; }
    finally { setBusy(false); }
  };

  const start = async (configuration: Configuration) => {
    setBusy(true); setError("");
    try {
      const created = await api.create(configuration.selectedTopics, configuration.selectedDifficulty,
        configuration.goals || "", configuration.numberOfQuestions);
      setStartingId(created.assessmentId);
      localStorage.setItem(storageKey, created.assessmentId);
      await selectQuestion(created.assessmentId);
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  };

  const next = async () => {
    if (!assessment) return;
    if (assessment.served.length >= assessment.numberOfQuestions) {
      await api.complete(assessment.assessmentId);
      await refresh(assessment.assessmentId);
      setStartingId(""); setPage("dashboard");
    } else await selectQuestion(assessment.assessmentId);
  };

  const active = assessment?.status === "ongoing" ? assessment : null;
  return <AppShell header={{ height: 70 }} navbar={{ width: 300, breakpoint: "sm", collapsed: { mobile: !opened, desktop: !opened } }}>
    <AppShell.Header><Group h="100%" px="md"><Burger opened={opened} onClick={toggle} size="sm" /><Title order={1}>CodeSensei</Title></Group></AppShell.Header>
    <AppShell.Navbar p="md"><Title order={4}>Navigation</Title><Stack p="lg">
      {["dashboard", "assessment"].map(name => <Button key={name} variant={page === name ? "filled" : "light"}
        disabled={!auth.isAuthenticated || busy} onClick={() => setPage(name)}>{name === "dashboard" ? "Dashboard" : "Assessment"}</Button>)}
    </Stack></AppShell.Navbar>
    <AppShell.Main><Container size="md" py="lg"><Stack>
      {error && <Alert color="red" title="Request could not finish">{error}</Alert>}
      {busy && <Group><Loader size="sm" /><Text c="dimmed">Loading assessment…</Text></Group>}
      {!auth.isAuthenticated ? <LoginPage onClick={() => auth.signinRedirect()} /> : page === "dashboard" ? <Stack>
        <Title order={2}>Your assessments</Title>
        {assessment ? <>
          <Text>{assessment.status === "complete" ? "Completed assessment" : "Assessment in progress"} · {assessment.served.length}/{assessment.numberOfQuestions} questions</Text>
          {assessment.results.map(item => <Card key={item.questionId} withBorder><Text fw={600}>{item.title}</Text>
            <Text c="dimmed">{item.result ? `${item.result.passed}/${item.result.total} tests passed · ${(item.result.executionTime * 1000).toFixed(2)} ms · ${item.result.memoryKb.toFixed(0)} KB` : "No execution result yet"}</Text></Card>)}
        </> : <Text c="dimmed">Start an assessment to build your performance history.</Text>}
        <Button disabled={busy} onClick={() => setPage("assessment")}>{active ? "Continue assessment" : "Start assessment"}</Button>
      </Stack> : active?.question ? <AgentAssessment key={`${active.assessmentId}:${active.question.questionId}`}
        api={api} assessmentId={active.assessmentId} question={active.question} onNext={next}
        finish={active.served.length >= active.numberOfQuestions} /> : startingId ?
        <Button disabled={busy} onClick={() => { selectQuestion(startingId).catch(() => {}); }}>Retry question selection</Button> :
        <NewAssessment handleSubmit={start} allowGoals />}
    </Stack></Container></AppShell.Main>
  </AppShell>;
}

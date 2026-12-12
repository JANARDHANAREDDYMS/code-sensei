import { useState } from "react";
import {
  Difficulty,
  Topic,
  type Configuration,
} from "../../common/CustomTypes";
import {
  Button,
  Fieldset,
  Group,
  MultiSelect,
  NumberInput,
  Textarea,
} from "@mantine/core";

interface NewAssessentProps {
  handleSubmit: (data: Configuration) => void | Promise<void>;
  allowGoals?: boolean;
}

function NewAssessentPage({ handleSubmit, allowGoals = false }: NewAssessentProps) {
  const [goals, setGoals] = useState("");
  const [topics, setTopics] = useState<Topic[]>([]);
  const [difficulty, setDifficulty] = useState<Difficulty[]>([]);
  const [duration, setDuration] = useState<number>(10);
  const [numberOfQuestions, setNumberOfQuestions] = useState<number>(2);
  const [disabled, setDisabled] = useState<boolean>(false);

  const handleSubmitNative = async () => {
    setDuration(10);
    if (topics.length === 0) {
      alert("Please select at least one topic");
      return;
    }
    if (difficulty.length === 0) {
      alert("Please select at least one difficulty");
      return;
    }
    if (numberOfQuestions < 2 || numberOfQuestions > 10) {
      alert("Number of questions should be between 2 and 10");
      return;
    }

    setDisabled(true);
    const configuration: Configuration = {
      goals,
      selectedTopics: topics,
      selectedDifficulty: difficulty,
      selectedDuration: duration,
      numberOfQuestions: numberOfQuestions,
    };
    try { await handleSubmit(configuration); } finally { setDisabled(false); }
  };

  return (
    <Fieldset legend="Select Assessment Configuration" disabled={disabled}>
      <MultiSelect
        label="Topics"
        placeholder="Select topics"
        data={Object.values(Topic)}
        value={topics}
        searchable
        nothingFoundMessage="No topics found"
        onChange={(selected) =>
          setTopics(selected.map((value) => value as Topic))
        }
        withAsterisk
        clearable
      />
      <MultiSelect
        label="Difficulty"
        placeholder="Select difficulty"
        data={Object.values(Difficulty)}
        value={difficulty}
        searchable
        nothingFoundMessage="No topics found"
        onChange={(selected) =>
          setDifficulty(selected.map((value) => value as Difficulty))
        }
        withAsterisk
        clearable
      />
      {allowGoals && <Textarea label="Practice goals" placeholder="What would you like to improve?" value={goals}
        maxLength={2000} onChange={event => setGoals(event.currentTarget.value)} mt="sm" />}
      <NumberInput
        label="Number of Questions"
        placeholder="Enter number of questions"
        value={numberOfQuestions}
        onChange={(value) => setNumberOfQuestions(Number(value))}
        min={2}
        max={10}
      />
      <Group justify="flex-end" mt="md">
        <Button onClick={handleSubmitNative} loading={disabled}>
          Submit
        </Button>
      </Group>
    </Fieldset>
  );
}

export default NewAssessentPage;

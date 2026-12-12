import { Badge, Button, Card, Group, Paper, ScrollArea, Text, TextInput } from "@mantine/core";
import { useEffect, useRef } from "react";
import type { MessageType } from "../../../common/CustomTypes";

interface ChatBotProps {
  messages: MessageType[];
  userMessage: string;
  setUserMessage: (data: any) => void;
  handleSend: () => void;
  disabled?: boolean;
  sending?: boolean;
}

function ChatBotComponent({
  messages,
  userMessage,
  setUserMessage,
  handleSend,
  disabled = false,
  sending = false,
}: ChatBotProps) {
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    scrollRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  return (
    <Card shadow="sm" padding="lg" radius="md" withBorder h={500}>
      <ScrollArea
        h="90%"
        w="100%"
        offsetScrollbars
        scrollHideDelay={500}
        p="md"
      >
        {messages.map((msg, index) => (
          <Group
            key={index}
            justify={msg.sender === "user" ? "flex-end" : "flex-start"}
            mb="xs"
          >
            <Paper
              shadow="xs"
              p="sm"
              radius="md"
              withBorder
              style={{
                backgroundColor: msg.sender === "user" ? "#228be6" : "#f1f3f5",
                color: msg.sender === "user" ? "white" : "black",
              }}
            >
              {msg.level && <Badge size="sm" variant="light" mb="xs">Level {msg.level} · {msg.level === 1 ? "Conceptual" : msg.level === 2 ? "Directional" : "Pseudocode"}</Badge>}
              <Text>{msg.text}</Text>
            </Paper>
          </Group>
        ))}
        <div ref={scrollRef} />
      </ScrollArea>
      <Group grow>
        <TextInput
          placeholder="Type a message..."
          value={userMessage}
          disabled={disabled}
          variant="filled"
          onChange={(e) => setUserMessage(e.currentTarget.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !disabled) handleSend();
          }}
        />
        <Button onClick={handleSend} disabled={disabled || !userMessage.trim()} loading={sending}>Send</Button>
      </Group>
    </Card>
  );
}

export default ChatBotComponent;

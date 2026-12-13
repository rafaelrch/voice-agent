"use client";

import { useState } from "react";
import type { AgentState } from "@livekit/components-react";

import { CallView, isInCall, type TranscriptLine } from "@/components/call-view";

const SAMPLE_LINES: TranscriptLine[] = [
  { id: "1", speaker: "receptionist", text: "TESTE: Olá! Aqui é a recepção da Ava. Como posso ajudar?" },
  { id: "2", speaker: "patient", text: "TESTE: Quero marcar uma consulta." },
  { id: "3", speaker: "receptionist", text: "TESTE: Claro! Para qual dia?" },
];

export function Call() {
  const [state, setState] = useState<AgentState>("disconnected");

  return (
    <CallView
      state={state}
      lines={isInCall(state) ? SAMPLE_LINES : []}
      onStart={() => setState("listening")}
      onEnd={() => setState("disconnected")}
    />
  );
}

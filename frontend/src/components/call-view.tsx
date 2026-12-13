"use client";

import type { AgentState, TrackReference } from "@livekit/components-react";

import { AgentAudioVisualizerAura } from "@/components/agents-ui/agent-audio-visualizer-aura";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export type TranscriptLine = {
  id: string;
  speaker: "patient" | "receptionist";
  text: string;
};

type CallViewProps = {
  state: AgentState;
  lines: TranscriptLine[];
  onStart: () => void;
  onEnd: () => void;
  audioTrack: TrackReference | undefined;
};

const STATE_LABELS: Record<AgentState, string> = {
  disconnected: "Pronta para atender",
  connecting: "Conectando…",
  "pre-connect-buffering": "Conectando…",
  initializing: "Chamando a recepcionista…",
  idle: "Na linha",
  listening: "Ouvindo…",
  thinking: "Pensando…",
  speaking: "Falando…",
  failed: "Não foi possível conectar",
};

export function stateLabel(state: AgentState): string {
  return STATE_LABELS[state];
}

export function isInCall(state: AgentState): boolean {
  return state !== "disconnected" && state !== "failed";
}

export function CallView({ state, lines, onStart, onEnd, audioTrack}: CallViewProps) {
  const inCall = isInCall(state);

  return (
    <div className="mx-auto flex w-full max-w-md flex-col items-center gap-6 px-6 py-10">
      <header className="text-center">
        <h1 className="text-2xl font-semibold">Ava - Clínica de Estética</h1>
        <p className="mt-2 text-sm text-muted-foreground">
          Marque, remarque ou cancele seu horário falando com a recepcionista.
        </p>
        <p className="mt-1 text-xs text-muted-foreground">
          A conversa é registrada para o atendimento da clínica.
        </p>
      </header>

      <AgentAudioVisualizerAura size="lg" state={state} themeMode="light" audioTrack={audioTrack} />

      <p role="status" aria-live="polite" className="text-sm font-medium">
        {stateLabel(state)}
      </p>

      {inCall ? (
        <Button size="lg" variant="destructive" onClick={onEnd}>
          Encerrar
        </Button>
      ) : (
        <Button size="lg" onClick={onStart}>
          Falar com a recepcionista
        </Button>
      )}

      <section aria-label="Transcrição" className="w-full">
        {lines.length === 0 ? (
          <p className="text-center text-sm text-muted-foreground">A conversa aparece aqui.</p>
        ) : (
          <ol className="flex flex-col gap-3">
            {lines.map((line) => (
              <li
                key={line.id}
                className={cn(
                  "max-w-[85%] rounded-lg px-3 py-2 text-sm",
                  line.speaker === "patient"
                    ? "self-end bg-primary text-primary-foreground"
                    : "self-start bg-muted",
                )}
              >
                <span className="block text-xs font-medium opacity-70">
                  {line.speaker === "patient" ? "Você" : "Recepcionista"}
                </span>
                {line.text}
              </li>
            ))}
          </ol>
        )}
      </section>
    </div>
  );
}

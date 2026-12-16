"use client";

import { useEffect, useRef, useState, type UIEvent } from "react";
import type { AgentState, TrackReference } from "@livekit/components-react";
import {
  AnimatePresence,
  animate,
  motion,
  useAnimationFrame,
  useMotionValue,
  useReducedMotion,
} from "motion/react";

import { AgentAudioVisualizerAura } from "@/components/agents-ui/agent-audio-visualizer-aura";
import { cn } from "@/lib/utils";

export type TranscriptLine = {
  id: string;
  speaker: "patient" | "receptionist";
  text: string;
};

export type CallError =
  | "microphone-denied"
  | "microphone-missing"
  | "microphone-busy"
  | "receptionist-unavailable"
  | "too-many-attempts"
  | "connection";

type CallViewProps = {
  state: AgentState;
  lines: TranscriptLine[];
  onStart: () => void;
  onEnd: () => void;
  audioTrack: TrackReference | undefined;
  patientTrack: TrackReference | undefined;
  patientSpeaking: boolean;
  error: CallError | null;
  audioBlocked: boolean;
  onEnableAudio: () => void;
};

// Azul quando a recepcionista fala (e em repouso), vermelho quando o paciente fala.
const RECEPTIONIST_COLOR = "#1FD5F9";
const PATIENT_COLOR = "#F43F5E";

// O detector de voz liga e desliga entre uma palavra e outra. Segurar o "paciente falando"
// por um instante evita a aura piscando entre vermelho e azul no meio de uma frase.
const PATIENT_RELEASE_MS = 500;

// Graus por segundo do giro enquanto conecta.
const CONNECTING_SPIN = 45;

// Distância do fim (px) em que o chat ainda conta como "no fim" e segue as mensagens novas.
const STICK_THRESHOLD_PX = 80;

// Curva das entradas: começa rápido e pousa devagar, sem quique.
const EASE_OUT_SOFT = [0.22, 1, 0.36, 1] as const;

// Curva da aura indo do centro para baixo: sai e chega devagar.
const EASE_IN_OUT_SOFT = [0.65, 0, 0.35, 1] as const;

// Texto pequeno embaixo da aura, mostrando o estado da ligação.
const STATE_LABELS: Record<AgentState, string> = {
  disconnected: "Toque na aura para falar com a recepcionista",
  connecting: "Conectando…",
  "pre-connect-buffering": "Conectando…",
  initializing: "Chamando a recepcionista…",
  idle: "Na linha",
  listening: "Ouvindo…",
  thinking: "Pensando…",
  speaking: "Falando…",
  failed: "Não foi possível conectar",
};

const ERROR_MESSAGES: Record<CallError, string> = {
  "microphone-denied": "Permita o uso do microfone no navegador para falar com a recepcionista.",
  "microphone-missing": "Nenhum microfone encontrado. Conecte um e tente de novo.",
  "microphone-busy": "O microfone está sendo usado por outro programa. Feche-o e tente de novo.",
  "receptionist-unavailable": "A recepcionista não está disponível agora. Tente de novo em instantes.",
  "too-many-attempts": "Muitas tentativas seguidas. Aguarde alguns minutos e tente de novo.",
  connection: "Não foi possível conectar. Tente de novo em instantes.",
};

function isInCall(state: AgentState): boolean {
  return state !== "disconnected" && state !== "failed";
}

function isConnecting(state: AgentState): boolean {
  return state === "connecting" || state === "initializing" || state === "pre-connect-buffering";
}

export function CallView({
  state,
  lines,
  onStart,
  onEnd,
  audioTrack,
  patientTrack,
  patientSpeaking,
  error,
  audioBlocked,
  onEnableAudio,
}: CallViewProps) {
  const inCall = isInCall(state);
  const patientActive = useHeldTrue(patientSpeaking && inCall, PATIENT_RELEASE_MS);

  // A recepcionista tem prioridade: se os dois falam ao mesmo tempo, a aura segue a voz dela.
  const showPatient = patientActive && state !== "speaking";

  function handleAuraClick() {
    if (!inCall) {
      onStart();
    } else if (audioBlocked) {
      onEnableAudio();
    } else {
      onEnd();
    }
  }

  // Avisos só aparecem quando há algo a fazer: um erro ou o som bloqueado pelo navegador.
  const notice = error
    ? ERROR_MESSAGES[error]
    : inCall && audioBlocked
      ? "Toque na aura para ativar o som."
      : null;

  return (
    <div className="flex h-dvh flex-col">
      {/* O chat só existe durante a ligação. Ao entrar, ele ocupa o espaço de cima e empurra
          a aura para baixo; o fade começa depois que a aura já está descendo. */}
      <AnimatePresence>
        {inCall && (
          <motion.div
            key="chat"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1, transition: { duration: 0.6, delay: 0.35 } }}
            exit={{ opacity: 0, transition: { duration: 0.3 } }}
            className="flex min-h-0 flex-1 flex-col"
          >
            <Transcript lines={lines} />
          </motion.div>
        )}
      </AnimatePresence>

      {/* Fora da ligação, esta área ocupa a tela toda e centraliza a aura; na ligação, encolhe
          para a base. Ela muda de tamanho de uma vez, e quem anima é o grupo de dentro. */}
      <div
        className={cn(
          "flex flex-col items-center",
          inCall ? "shrink-0 justify-end pb-8" : "flex-1 justify-center",
        )}
      >
        {/* layout="position": o Motion mede onde o grupo estava e onde ficou e desliza entre
            os dois (técnica FLIP). Só a posição: animar o tamanho esticaria a aura. */}
        <motion.div
          layout="position"
          transition={{ layout: { duration: 0.9, ease: EASE_IN_OUT_SOFT } }}
          className="flex flex-col items-center gap-3"
        >
          <AnimatePresence mode="wait">
            {notice && (
              <motion.p
                key={notice}
                role="alert"
                initial={{ opacity: 0, y: 6 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: 6 }}
                transition={{ duration: 0.35, ease: EASE_OUT_SOFT }}
                className="max-w-xs text-center text-sm text-muted-foreground"
              >
                {notice}
              </motion.p>
            )}
          </AnimatePresence>

          <AuraButton
            state={showPatient ? "speaking" : state}
            color={showPatient ? PATIENT_COLOR : RECEPTIONIST_COLOR}
            track={showPatient ? patientTrack : audioTrack}
            spinning={isConnecting(state)}
            breathing={!inCall}
            label={inCall ? "Encerrar a ligação" : "Falar com a recepcionista"}
            onClick={handleAuraClick}
          />

          {/* O texto troca com um fade cruzado curto, para não piscar a cada mudança de estado. */}
          <div role="status" aria-live="polite" className="h-5">
            <AnimatePresence mode="wait" initial={false}>
              <motion.p
                key={STATE_LABELS[state]}
                initial={{ opacity: 0, y: 4 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -4 }}
                transition={{ duration: 0.25, ease: EASE_OUT_SOFT }}
                className="text-sm text-neutral-500"
              >
                {STATE_LABELS[state]}
              </motion.p>
            </AnimatePresence>
          </div>
        </motion.div>
      </div>
    </div>
  );
}

type TranscriptProps = {
  lines: TranscriptLine[];
};

// O chat ocupa todo o espaço acima da aura e segue a última mensagem sozinho. Se o paciente
// rolar para cima para reler, ele para de seguir, e volta quando o paciente desce até o fim.
function Transcript({ lines }: TranscriptProps) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const contentRef = useRef<HTMLOListElement>(null);
  const stickRef = useRef(true);
  const lastTopRef = useRef(0);

  // O texto da recepcionista chega aos pedaços e faz a mesma mensagem crescer. Por isso
  // observamos o tamanho do conteúdo, e não só a chegada de mensagens novas.
  useEffect(() => {
    const scroller = scrollRef.current;
    const content = contentRef.current;
    if (!scroller || !content) return;

    const observer = new ResizeObserver(() => {
      if (stickRef.current) {
        scroller.scrollTo({ top: scroller.scrollHeight, behavior: "smooth" });
      }
    });
    observer.observe(content);
    return () => observer.disconnect();
  }, []);

  function handleScroll(event: UIEvent<HTMLDivElement>) {
    const el = event.currentTarget;
    const distance = el.scrollHeight - el.scrollTop - el.clientHeight;

    if (distance < STICK_THRESHOLD_PX) {
      stickRef.current = true;
    } else if (el.scrollTop < lastTopRef.current) {
      // Só solta quando o movimento é para cima: a própria rolagem suave até o fim
      // também gera eventos longe do fim, e eles não podem desligar o seguir.
      stickRef.current = false;
    }
    lastTopRef.current = el.scrollTop;
  }

  return (
    <div
      ref={scrollRef}
      onScroll={handleScroll}
      aria-label="Conversa"
      className="min-h-0 flex-1 overflow-y-auto [mask-image:linear-gradient(to_bottom,transparent,black_32px,black_calc(100%-48px),transparent)]"
    >
      <ol ref={contentRef} className="mx-auto flex w-full max-w-3xl flex-col gap-6 px-6 pt-16 pb-12">
        {lines.map((line) => (
          <motion.li
            key={line.id}
            initial={{ opacity: 0, y: 12, filter: "blur(4px)" }}
            animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
            transition={{ duration: 0.5, ease: EASE_OUT_SOFT }}
            className={cn(
              "text-base leading-relaxed",
              line.speaker === "patient"
                ? "max-w-[75%] self-end rounded-3xl bg-neutral-100 px-5 py-2.5 text-neutral-900"
                : "max-w-[85%] self-start text-neutral-900",
            )}
          >
            <span className="sr-only">{line.speaker === "patient" ? "Você: " : "Recepcionista: "}</span>
            {line.text}
          </motion.li>
        ))}
      </ol>
    </div>
  );
}

type AuraButtonProps = {
  state: AgentState;
  color: `#${string}`;
  track: TrackReference | undefined;
  spinning: boolean;
  breathing: boolean;
  label: string;
  onClick: () => void;
};

// A aura é o botão: um toque liga, outro encerra.
function AuraButton({ state, color, track, spinning, breathing, label, onClick }: AuraButtonProps) {
  const reducedMotion = useReducedMotion();
  const rotate = useMotionValue(0);
  const spin = useMotionValue(0);

  // O giro acelera e desacelera numa curva, em vez de começar e parar de uma vez.
  useEffect(() => {
    const target = spinning && !reducedMotion ? CONNECTING_SPIN : 0;
    const controls = animate(spin, target, { duration: 1.4, ease: "easeInOut" });
    return () => controls.stop();
  }, [spinning, reducedMotion, spin]);

  useAnimationFrame((_, delta) => {
    const speed = spin.get();
    if (speed !== 0) {
      rotate.set((rotate.get() + (speed * delta) / 1000) % 360);
    }
  });

  return (
    // Fora da ligação, a aura "respira": cresce e volta devagar. Na ligação, para em 1.
    <motion.div
      animate={breathing && !reducedMotion ? { scale: [1, 1.05, 1] } : { scale: 1 }}
      transition={
        breathing && !reducedMotion
          ? { duration: 3.2, ease: "easeInOut", repeat: Infinity }
          : { duration: 0.6, ease: "easeOut" }
      }
    >
      <motion.button
        type="button"
        aria-label={label}
        title={label}
        onClick={onClick}
        style={{ rotate }}
        whileHover={{ scale: 1.03 }}
        whileTap={{ scale: 0.97 }}
        transition={{ type: "spring", stiffness: 260, damping: 26 }}
        className="cursor-pointer rounded-full outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
      >
        {/* A máscara redonda apaga o quadrado quase transparente do canvas, que aparecia ao girar. */}
        <AgentAudioVisualizerAura
          size="lg"
          state={state}
          color={color}
          themeMode="light"
          audioTrack={track}
          style={{ height: 176 }}
          className="[mask-image:radial-gradient(circle,black_50%,transparent_70%)]"
        />
      </motion.button>
    </motion.div>
  );
}

// Devolve true enquanto o valor é true e por mais `releaseMs` depois que ele volta a false.
function useHeldTrue(value: boolean, releaseMs: number): boolean {
  const [held, setHeld] = useState(value);

  // Ajuste durante o render (padrão da documentação do React): liga na hora, sem esperar efeito.
  if (value && !held) {
    setHeld(true);
  }

  useEffect(() => {
    if (value || !held) return;
    const timer = setTimeout(() => setHeld(false), releaseMs);
    return () => clearTimeout(timer);
  }, [value, held, releaseMs]);

  return value || held;
}

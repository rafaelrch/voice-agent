"use client";

import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import {
  RoomAudioRenderer,
  SessionProvider,
  useAgent,
  useAudioPlayback,
  useIsSpeaking,
  useLocalParticipant,
  useSession,
  useSessionContext,
  useSessionMessages,
  type ReceivedMessage,
  type TrackReference,
} from "@livekit/components-react";
import { MediaDeviceFailure, Track, TokenSource } from "livekit-client";

import { CallView, type CallError, type TranscriptLine } from "@/components/call-view";

const TOKEN_SOURCE = TokenSource.endpoint(`${process.env.NEXT_PUBLIC_API_URL}/token`);
const RECEPTIONIST_UNAVAILABLE: CallError = "receptionist-unavailable";
const TOKEN_RATE_LIMITED = /^Error generating token from endpoint .+: received 429 \//;
const AGENT_CONNECT_TIMEOUT_MS = 45_000;

export function Call() {
  const session = useSession(TOKEN_SOURCE, { agentConnectTimeoutMilliseconds: AGENT_CONNECT_TIMEOUT_MS });

  return (
    <SessionProvider session={session}>
      <RoomAudioRenderer />
      <Suspense fallback={null}>
        <CallContent />
      </Suspense>
    </SessionProvider>
  );
}

function CallContent() {
  const session = useSessionContext();
  const agent = useAgent();
  const { messages } = useSessionMessages();
  const { canPlayAudio, startAudio } = useAudioPlayback(session.room);
  // Quem fala do lado de cá: o LiveKit marca o participante local como "falando" pelo
  // detector de voz do servidor. A trilha do microfone faz a aura pulsar com a voz do paciente.
  const { localParticipant, microphoneTrack } = useLocalParticipant();
  const patientSpeaking = useIsSpeaking(localParticipant);
  const patientTrack = useMemo<TrackReference | undefined>(
    () =>
      microphoneTrack
        ? { participant: localParticipant, publication: microphoneTrack, source: Track.Source.Microphone }
        : undefined,
    [localParticipant, microphoneTrack],
  );
  const [error, setError] = useState<CallError | null>(null);
  const attemptRef = useRef<AbortController | null>(null);
  const { end } = session;

  useEffect(() => {
    if (agent.state === "failed") {
      attemptRef.current?.abort(RECEPTIONIST_UNAVAILABLE);
      void end();
    }
  }, [agent.state, end]);

  async function handleStart() {
    const attempt = new AbortController();
    attemptRef.current = attempt;
    setError(null);

    try {
      await session.start({ signal: attempt.signal });
    } catch (startError) {
      if (attempt.signal.aborted) {
        if (attempt.signal.reason === RECEPTIONIST_UNAVAILABLE) {
          setError(RECEPTIONIST_UNAVAILABLE);
        }
        return;
      }
      setError(toCallError(startError));
      await end();
    }
  }

  async function handleEnd() {
    attemptRef.current?.abort();
    await end();
  }

  return (
    <CallView
      state={agent.state}
      lines={toTranscriptLines(messages)}
      onStart={handleStart}
      onEnd={handleEnd}
      audioTrack={agent.microphoneTrack}
      patientTrack={patientTrack}
      patientSpeaking={patientSpeaking}
      error={error}
      audioBlocked={!canPlayAudio}
      onEnableAudio={() => startAudio()}
    />
  );
}

function toCallError(error: unknown): CallError {
  if (!(error instanceof Error)) {
    return "connection";
  }
  if (TOKEN_RATE_LIMITED.test(error.message)) {
    return "too-many-attempts";
  }

  switch (MediaDeviceFailure.getFailure(error)) {
    case MediaDeviceFailure.PermissionDenied:
      return "microphone-denied";
    case MediaDeviceFailure.NotFound:
      return "microphone-missing";
    case MediaDeviceFailure.DeviceInUse:
      return "microphone-busy";
    default:
      return "connection";
  }
}

function toTranscriptLines(messages: ReceivedMessage[]): TranscriptLine[] {
    const lines: TranscriptLine[] = []

    for (const message of messages){
      if (message.type == "userTranscript"){
        lines.push(
          {
            id: message.id,
            speaker: "patient",
            text: message.message
          }
        )
      } else if (message.type == "agentTranscript"){
        lines.push(
          {
            id: message.id,
            speaker: "receptionist",
            text: message.message
          }
        )
      }
    }
    return lines
    
}

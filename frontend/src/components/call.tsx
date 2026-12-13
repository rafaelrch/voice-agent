"use client";

import { Suspense } from "react";
import {
  RoomAudioRenderer,
  SessionProvider,
  useAgent,
  useSession,
  useSessionContext,
  useSessionMessages,
  type ReceivedMessage,
} from "@livekit/components-react";
import { TokenSource } from "livekit-client";

import { CallView, type TranscriptLine } from "@/components/call-view";

const TOKEN_SOURCE = TokenSource.endpoint(`${process.env.NEXT_PUBLIC_API_URL}/token`);

export function Call() {
  const session = useSession(TOKEN_SOURCE);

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

  return (
    <CallView
      state={agent.state}
      lines={toTranscriptLines(messages)}
      onStart={() => session.start()}
      onEnd={() => session.end()}
      audioTrack={agent.microphoneTrack}
    />
  );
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

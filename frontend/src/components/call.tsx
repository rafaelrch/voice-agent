"use client";

import {
  RoomAudioRenderer,
  SessionProvider,
  useAgent,
  useSession,
  useSessionContext,
} from "@livekit/components-react";
import { TokenSource } from "livekit-client";

import { CallView } from "@/components/call-view";

const TOKEN_SOURCE = TokenSource.endpoint(`${process.env.NEXT_PUBLIC_API_URL}/token`);

export function Call() {
  const session = useSession(TOKEN_SOURCE);

  return (
    <SessionProvider session={session}>
      <RoomAudioRenderer />
      <CallContent />
    </SessionProvider>
  );
}

function CallContent() {
  const session = useSessionContext();
  const agent = useAgent();

  return (
    <CallView
      state={agent.state}
      lines={[]}
      onStart={() => session.start()}
      onEnd={() => session.end()}
      audioTrack={agent.microphoneTrack}
    />
  );
}

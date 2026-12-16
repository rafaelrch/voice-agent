// Modificado no agente-voz (não é mais idêntico ao do LiveKit): transições mais longas,
// um estado de "morfismo" ao conectar e o tamanho seguindo a voz com uma mola.
import { useEffect, useRef, useState, useCallback } from 'react';
import { type LocalAudioTrack, type RemoteAudioTrack } from 'livekit-client';
import {
  type AnimationPlaybackControlsWithThen,
  type ValueAnimationTransition,
  animate,
  useMotionValue,
  useMotionValueEvent,
} from 'motion/react';
import {
  type AgentState,
  type TrackReference,
  type TrackReferenceOrPlaceholder,
  useTrackVolume,
} from '@livekit/components-react';
import {
  type AgentMotionPreference,
  pulseForMotion,
  speedForMotion,
  useAgentMotion,
  voiceForMotion,
} from '@/hooks/agents-ui/use-agent-motion';

const DEFAULT_SPEED = 10;
const DEFAULT_AMPLITUDE = 2;
const DEFAULT_FREQUENCY = 0.5;
const DEFAULT_SCALE = 0.2;
const DEFAULT_BRIGHTNESS = 1.5;
const DEFAULT_TRANSITION: ValueAnimationTransition = { duration: 0.9, ease: 'easeInOut' };
// Ao conectar, a turbulência sobe e desce devagar: a forma se deforma e volta (morfismo).
const MORPH_TRANSITION: ValueAnimationTransition = {
  duration: 1.6,
  ease: 'easeInOut',
  repeat: Infinity,
  repeatType: 'mirror',
};
// Antes da ligação: brilho subindo e descendo devagar, como uma respiração.
const BREATH_TRANSITION: ValueAnimationTransition = {
  duration: 2.4,
  ease: 'easeInOut',
  repeat: Infinity,
  repeatType: 'mirror',
};
// O tamanho segue o volume da voz com uma mola: acompanha rápido, mas sem tremer.
const VOICE_SPRING: ValueAnimationTransition = { type: 'spring', stiffness: 170, damping: 24 };
const DEFAULT_PULSE_TRANSITION: ValueAnimationTransition = {
  duration: 0.35,
  ease: 'easeOut',
  repeat: Infinity,
  repeatType: 'mirror',
};

function useAnimatedValue<T>(initialValue: T) {
  const [value, setValue] = useState(initialValue);
  const motionValue = useMotionValue(initialValue);
  const controlsRef = useRef<AnimationPlaybackControlsWithThen | null>(null);
  useMotionValueEvent(motionValue, 'change', (value) => setValue(value as T));

  const animateFn = useCallback(
    (targetValue: T | T[], transition: ValueAnimationTransition) => {
      controlsRef.current = animate(motionValue, targetValue, transition);
    },
    [motionValue],
  );

  return { value, motionValue, controls: controlsRef, animate: animateFn };
}

export function useAgentAudioVisualizerAura(
  state: AgentState | undefined,
  audioTrack?: LocalAudioTrack | RemoteAudioTrack | TrackReferenceOrPlaceholder,
  volumeProp?: number,
  motionPreference: AgentMotionPreference = 'auto',
) {
  const motion = useAgentMotion(motionPreference);
  const [speed, setSpeed] = useState(DEFAULT_SPEED);
  const {
    value: scale,
    animate: animateScale,
    motionValue: scaleMotionValue,
  } = useAnimatedValue(DEFAULT_SCALE);
  const { value: amplitude, animate: animateAmplitude } = useAnimatedValue(DEFAULT_AMPLITUDE);
  const pulseAmplitude = useCallback(
    (from: number, to: number) => {
      const { target, transition } = pulseForMotion(from, to, MORPH_TRANSITION, motion);
      animateAmplitude(target, transition);
    },
    [motion, animateAmplitude],
  );
  const { value: frequency, animate: animateFrequency } = useAnimatedValue(DEFAULT_FREQUENCY);
  const { value: brightness, animate: animateBrightness } = useAnimatedValue(DEFAULT_BRIGHTNESS);
  // The brightness pulse: calm makes it slow and shallow, still holds the middle
  const pulseBrightness = useCallback(
    (from: number, to: number) => {
      const { target, transition } = pulseForMotion(from, to, DEFAULT_PULSE_TRANSITION, motion);
      animateBrightness(target, transition);
    },
    [motion, animateBrightness],
  );

  const trackVolume = useTrackVolume(audioTrack as TrackReference, {
    fftSize: 512,
    smoothingTimeConstant: 0.55,
  });
  const volume = volumeProp ?? trackVolume;

  useEffect(() => {
    switch (state) {
      case 'failed':
      case 'disconnected': {
        // Fora da ligação: forma calma e um pulso leve de brilho, convidando ao toque.
        setSpeed(speedForMotion(8, motion));
        animateScale(0.22, DEFAULT_TRANSITION);
        animateAmplitude(0.9, DEFAULT_TRANSITION);
        animateFrequency(0.4, DEFAULT_TRANSITION);
        const breath = pulseForMotion(0.9, 1.6, BREATH_TRANSITION, motion);
        animateBrightness(breath.target, breath.transition);
        return;
      }
      case 'idle':
        setSpeed(speedForMotion(10, motion));
        animateScale(0.2, DEFAULT_TRANSITION);
        animateAmplitude(1.2, DEFAULT_TRANSITION);
        animateFrequency(0.4, DEFAULT_TRANSITION);
        animateBrightness(1.0, DEFAULT_TRANSITION);
        return;
      case 'connecting':
      case 'initializing':
      case 'pre-connect-buffering':
        // Girando (o giro fica no CallView) e se deformando enquanto a ligação não abre.
        setSpeed(speedForMotion(25, motion));
        animateScale(0.24, DEFAULT_TRANSITION);
        animateFrequency(0.55, DEFAULT_TRANSITION);
        pulseAmplitude(0.9, 1.9);
        pulseBrightness(1.0, 1.8);
        return;
      case 'listening':
        setSpeed(speedForMotion(20, motion));
        animateScale(
          0.3,
          motion === 'full' ? { type: 'spring', duration: 1.2, bounce: 0.2 } : DEFAULT_TRANSITION,
        );
        animateAmplitude(1.0, DEFAULT_TRANSITION);
        animateFrequency(0.7, DEFAULT_TRANSITION);
        pulseBrightness(1.5, 2.0);
        return;
      case 'thinking':
        setSpeed(speedForMotion(30, motion));
        animateScale(0.3, DEFAULT_TRANSITION);
        animateAmplitude(0.5, DEFAULT_TRANSITION);
        animateFrequency(1, DEFAULT_TRANSITION);
        pulseBrightness(0.5, 2.5);
        return;
      case 'speaking':
        setSpeed(speedForMotion(70, motion));
        animateScale(0.3, DEFAULT_TRANSITION);
        animateAmplitude(0.75, DEFAULT_TRANSITION);
        animateFrequency(1.25, DEFAULT_TRANSITION);
        animateBrightness(1.5, DEFAULT_TRANSITION);
        return;
    }
  }, [
    state,
    motion,
    pulseBrightness,
    pulseAmplitude,
    animateScale,
    animateAmplitude,
    animateFrequency,
    animateBrightness,
  ]);

  useEffect(() => {
    if (state === 'speaking' && volume > 0 && motion !== 'still') {
      // O tamanho segue a voz. A mola parte da posição e da velocidade atuais, então pode
      // interromper a transição de estado sem salto (antes era duration: 0, um degrau por quadro).
      animateScale(voiceForMotion(0.3, 0.22 + 0.22 * volume, motion), VOICE_SPRING);
    }
  }, [
    state,
    volume,
    motion,
    scaleMotionValue,
    animateScale,
    animateAmplitude,
    animateFrequency,
    animateBrightness,
  ]);

  return {
    speed,
    scale,
    amplitude,
    frequency,
    brightness,
  };
}

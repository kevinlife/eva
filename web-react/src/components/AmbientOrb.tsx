import React from 'react';
import type { VisualStyle } from '../types/eva';

export interface AmbientOrbProps {
  readonly visualStyle: VisualStyle;
  readonly className?: string;
}

/**
 * 風格一「極簡溫潤治癒美學」專屬絲滑漸變呼吸光球。
 * 切換至風格二「絲絨映畫典藏誌」時改為極淡劇院聚光背景，不干擾建築感線條。
 */
export const AmbientOrb: React.FC<AmbientOrbProps> = ({
  visualStyle,
  className = '',
}) => {
  if (visualStyle === 'velvet') {
    return (
      <div
        aria-hidden="true"
        className={`pointer-events-none fixed inset-x-0 top-0 -z-10 h-72 bg-gradient-to-b from-gold/5 via-transparent to-transparent dark:from-gold/10 ${className}`}
      />
    );
  }

  return (
    <div
      aria-hidden="true"
      className={`pointer-events-none fixed inset-x-0 top-0 -z-10 overflow-hidden ${className}`}
    >
      <div className="rhapsody-orb-stage absolute left-1/2 top-[-96px] h-[360px] w-[540px] rounded-full blur-3xl sm:h-[420px] sm:w-[760px]" />
    </div>
  );
};

export default AmbientOrb;

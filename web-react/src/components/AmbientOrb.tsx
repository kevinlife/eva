import React from 'react';

export interface AmbientOrbProps {
  readonly className?: string;
}

/**
 * 溫潤治癒美學絲滑漸變呼吸光球背景層。
 */
export const AmbientOrb: React.FC<AmbientOrbProps> = ({ className = '' }) => {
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

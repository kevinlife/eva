import React, { useEffect } from 'react';
import type { PathMode, PlayMediaTarget, VideoDetailResponse, VideoPatchPayload } from '../types/eva';
import DetailInspector from './DetailInspector';

export interface DetailDrawerProps {
  readonly open: boolean;
  readonly detail: VideoDetailResponse | null;
  readonly loading: boolean;
  readonly saving: boolean;
  readonly error: string | null;
  readonly pathMode: PathMode;
  readonly readonlyMode?: boolean;
  readonly onClose: () => void;
  readonly onSelectActor: (actorName: string) => void;
  readonly onCopyText: (text: string, label: string) => void;
  readonly onSaveMetadata: (payload: VideoPatchPayload) => Promise<void>;
  readonly onCoverFilled?: (videoId: number) => void;
  readonly onOpenIntake?: (videoId: number) => void;
  readonly onPlayMedia?: (target: PlayMediaTarget) => void;
  readonly onToggleFavorite?: (videoId: number, nextFavorite: boolean) => void;
  readonly onNotify?: (message: string, tone?: 'info' | 'success' | 'error') => void;
}

export const DetailDrawer: React.FC<DetailDrawerProps> = ({
  open,
  detail,
  loading,
  saving,
  error,
  pathMode,
  readonlyMode = false,
  onClose,
  onSelectActor,
  onCopyText,
  onSaveMetadata,
  onCoverFilled,
  onOpenIntake,
  onPlayMedia,
  onToggleFavorite,
  onNotify,
}) => {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="作品詳情檢視"
      className="fixed inset-0 z-40 flex justify-end bg-canvas/60 backdrop-blur-sm dark:bg-canvas/75"
      onClick={onClose}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="mt-auto h-[90dvh] w-full overflow-hidden rounded-t-theme-card border border-hairline bg-surface shadow-2xl dark:border-hairline dark:bg-surface sm:mt-0 sm:h-full sm:max-w-[540px] sm:rounded-l-theme-card sm:rounded-tr-none"
      >
        <DetailInspector
          detail={detail}
          loading={loading}
          saving={saving}
          error={error}
          pathMode={pathMode}
          readonlyMode={readonlyMode}
          showCloseButton
          onClose={onClose}
          onSelectActor={(actor) => {
            onSelectActor(actor);
            onClose();
          }}
          onCopyText={onCopyText}
          onSaveMetadata={onSaveMetadata}
          onCoverFilled={onCoverFilled}
          onOpenIntake={onOpenIntake}
          onPlayMedia={onPlayMedia}
          onToggleFavorite={onToggleFavorite}
          onNotify={onNotify}
        />
      </div>
    </div>
  );
};

export default DetailDrawer;

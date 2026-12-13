import { AlertCircle, CheckCircle2, Compass, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";

export function EmptyState({
  title,
  description,
  actionLabel,
  onAction,
}: {
  title: string;
  description: string;
  actionLabel?: string;
  onAction?: () => void;
}) {
  return (
    <Card>
      <CardContent className="flex flex-col items-center justify-center py-14 text-center">
        <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-full bg-subtle text-ink-muted">
          <Compass className="h-5 w-5" />
        </div>
        <h3 className="text-sm font-semibold text-ink">{title}</h3>
        <p className="mt-1 max-w-md text-[13px] text-ink-muted">{description}</p>
        {actionLabel && onAction && (
          <Button className="mt-4" size="sm" onClick={onAction}>
            {actionLabel}
          </Button>
        )}
      </CardContent>
    </Card>
  );
}

export function ErrorBanner({
  message,
  onDismiss,
}: {
  message: string;
  onDismiss?: () => void;
}) {
  return (
    <div
      role="alert"
      className="flex items-start justify-between gap-3 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-[13px] text-rose-800"
    >
      <div className="flex items-start gap-2.5">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
        <span>{message}</span>
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          className="text-xs font-medium text-rose-700 underline-offset-2 hover:underline"
        >
          Dismiss
        </button>
      )}
    </div>
  );
}

export function SuccessBanner({ message }: { message: string }) {
  return (
    <div className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-[13px] text-emerald-800">
      <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
      <span>{message}</span>
    </div>
  );
}

export function LoadingPanel({ message = "Running market analysis…" }: { message?: string }) {
  return (
    <Card>
      <CardContent className="flex items-center gap-3 py-8">
        <Loader2 className="h-5 w-5 animate-spin text-accent" />
        <div>
          <p className="text-sm font-medium text-ink">{message}</p>
          <p className="text-xs text-ink-muted">
            Executing LangGraph workflow across Adzuna &amp; Gemini without synthetic fallbacks.
          </p>
        </div>
      </CardContent>
    </Card>
  );
}


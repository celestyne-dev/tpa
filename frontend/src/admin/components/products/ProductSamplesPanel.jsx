import { Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Button } from "@/components/ui/Button";
import { ErrorState } from "@/components/ui/ErrorState";
import { formatBytes } from "@/utils/format";
import { useAdminApi } from "../../adminApiContext";
import { useNotify } from "../notifyContext";
import { UploadForm } from "./ProductFilesPanel";

const SAMPLE_ACCEPT =
  ".pdf,.epub,.mp3,.m4a,application/pdf,application/epub+zip,audio/mpeg,audio/mp4";

/**
 * Free public samples (up to three). Kept apart from the paid files above: anyone can
 * download a sample while the product is published; paid files are never reachable here.
 */
export function ProductSamplesPanel({ productId, canManage }) {
  const api = useAdminApi();
  const notify = useNotify();
  const [state, setState] = useState({ data: null, error: null });
  const load = useCallback(async () => {
    try {
      const res = await api.products.samples(productId);
      setState({ data: res.data, error: null });
    } catch (error) {
      setState({ data: null, error });
    }
  }, [api, productId]);
  useEffect(() => {
    let live = true;
    api.products
      .samples(productId)
      .then((res) => live && setState({ data: res.data, error: null }))
      .catch((error) => live && setState({ data: null, error }));
    return () => {
      live = false;
    };
  }, [api, productId]);
  const samples = state.data ?? [];
  return (
    <section aria-labelledby="samples-heading" className="mt-8 space-y-3">
      <h2 id="samples-heading" className="text-lg font-semibold">
        Free public samples
      </h2>
      <p className="text-sm text-muted">
        Shown on the product page for anyone to download or listen to. Never upload paid content
        here — paid files stay in the protected list above.
      </p>
      {state.error && <ErrorState error={state.error} />}
      <ul className="space-y-2" aria-label="Samples">
        {samples.map((s) => (
          <li key={s.id} className="flex items-center gap-3 rounded-xl bg-white p-3 text-sm">
            <span className="flex-1">
              {s.title} · {s.format} · {formatBytes(s.size_bytes)}
              {s.scan_status === "pending" && " · awaiting malware scan"}
            </span>
            {canManage && (
              <Button
                size="sm"
                variant="secondary"
                aria-label={`Remove sample ${s.title}`}
                onClick={async () => {
                  try {
                    await api.products.removeSample(productId, s.id);
                    notify("Sample removed.");
                    load();
                  } catch (error) {
                    notify(error.message, "error");
                  }
                }}
              >
                <Trash2 aria-hidden />
              </Button>
            )}
          </li>
        ))}
      </ul>
      {canManage && samples.length < 3 && (
        <UploadForm
          label="Upload sample"
          withMeta={false}
          accept={SAMPLE_ACCEPT}
          hint="Choose or drop a PDF, EPUB, MP3 or M4A sample (up to 25 MB)"
          onUpload={async (file, fields, onProgress) => {
            await api.products.uploadSample(productId, file, fields, onProgress);
            notify("Sample added.");
            load();
          }}
        />
      )}
    </section>
  );
}

import { ChevronLeft, ChevronRight, Expand } from "lucide-react";
import { useState } from "react";
import { cn } from "@/utils/format";

/**
 * Product preview pages, mockups and spreads (Commerce Studio 2027).
 *
 * Nothing is ever cropped: the selected image is shown whole (object-contain) inside a
 * frame whose height is capped, so portrait pages, square images and landscape spreads all
 * fit. Thumbnails are buttons (keyboard and screen-reader friendly); arrow keys move
 * between images; "View full size" opens the original image.
 */
export function ProductGallery({ images, title }) {
  const [index, setIndex] = useState(0);
  if (!images?.length) return null;
  const current = images[Math.min(index, images.length - 1)];
  const count = images.length;
  const go = (step) => setIndex((i) => (i + step + count) % count);
  const orientation =
    current.width && current.height
      ? current.width > current.height * 1.15
        ? "landscape"
        : current.height > current.width * 1.15
          ? "portrait"
          : "square"
      : "unknown";

  return (
    <section aria-labelledby="gallery-heading" className="mt-12">
      <h2 id="gallery-heading" className="text-2xl font-medium">
        Look inside
      </h2>
      <div
        className="mt-5 rounded-2xl border border-charcoal/10 bg-beige/60 p-3 sm:p-5"
        onKeyDown={(e) => {
          if (count < 2) return;
          if (e.key === "ArrowRight") go(1);
          if (e.key === "ArrowLeft") go(-1);
        }}
      >
        <figure className="m-0" data-orientation={orientation}>
          <div className="relative flex h-[min(70vh,34rem)] min-h-56 items-center justify-center">
            <img
              src={current.src}
              srcSet={current.srcset || undefined}
              sizes="(min-width: 1024px) 720px, 100vw"
              alt={current.alt || `${title}: preview ${index + 1} of ${count}`}
              width={current.width}
              height={current.height}
              loading={index === 0 ? "eager" : "lazy"}
              decoding="async"
              className="max-h-full max-w-full rounded-lg object-contain shadow-sm"
            />
            {count > 1 && (
              <>
                <button
                  type="button"
                  onClick={() => go(-1)}
                  aria-label="Previous image"
                  className="absolute top-1/2 left-1 grid size-10 -translate-y-1/2 place-items-center rounded-full bg-white/90 text-charcoal shadow focus-visible:ring-2 focus-visible:ring-sage-600"
                >
                  <ChevronLeft aria-hidden className="size-5" />
                </button>
                <button
                  type="button"
                  onClick={() => go(1)}
                  aria-label="Next image"
                  className="absolute top-1/2 right-1 grid size-10 -translate-y-1/2 place-items-center rounded-full bg-white/90 text-charcoal shadow focus-visible:ring-2 focus-visible:ring-sage-600"
                >
                  <ChevronRight aria-hidden className="size-5" />
                </button>
              </>
            )}
          </div>
          <figcaption className="mt-3 flex flex-wrap items-center justify-between gap-2 text-sm text-muted">
            <span aria-live="polite">
              {current.caption || current.alt || "Preview"}
              {count > 1 && ` · ${index + 1} of ${count}`}
            </span>
            <a
              href={current.full || current.src}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 underline underline-offset-4"
            >
              <Expand aria-hidden className="size-4" /> View full size
            </a>
          </figcaption>
        </figure>
        {count > 1 && (
          <ul className="mt-4 flex gap-3 overflow-x-auto pb-1" aria-label="Choose an image">
            {images.map((image, i) => (
              <li key={image.src} className="shrink-0">
                <button
                  type="button"
                  onClick={() => setIndex(i)}
                  aria-label={`Show image ${i + 1}${image.alt ? `: ${image.alt}` : ""}`}
                  aria-current={i === index ? "true" : undefined}
                  className={cn(
                    "grid size-20 place-items-center overflow-hidden rounded-lg border bg-white p-1 sm:size-24",
                    i === index
                      ? "border-sage-700 ring-2 ring-sage-600"
                      : "border-charcoal/10 hover:border-charcoal/30",
                  )}
                >
                  <img
                    src={image.src}
                    alt=""
                    loading="lazy"
                    decoding="async"
                    className="h-full w-full object-contain"
                  />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

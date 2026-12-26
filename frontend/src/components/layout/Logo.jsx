import { Link } from "react-router";
import { siteConfig } from "@/config/site";
import { useSite } from "@/hooks/useContent";
import { cn } from "@/utils/format";

export function LogoMark({ className }) {
  return (
    <svg viewBox="0 0 40 40" aria-hidden className={cn("size-9", className)}>
      <circle cx="20" cy="20" r="19" className="fill-sage-700" />
      <path d="M9 25.5h22" className="stroke-ivory" strokeWidth="1.8" strokeLinecap="round" />
      <path d="M13 25.5a7 7 0 0 1 14 0" className="fill-gold-300" />
      <path
        d="M20 12.5v2.6M12.3 15.7l1.8 1.8M27.7 15.7l-1.8 1.8"
        className="stroke-gold-300"
        strokeWidth="1.8"
        strokeLinecap="round"
      />
    </svg>
  );
}

/** Site logo: the CMS logo image (Branding) or the built-in mark, plus the wordmark. */
/**
 * `header` sizes the wordmark for the site header, which shares one row with the menu: a
 * slightly smaller mark and name on phones, and a tighter strapline on phones and on desktops
 * where the full menu is shown, so the row fits the content width without overflowing.
 */
export function Logo({ invert = false, header = false }) {
  const { data: site } = useSite();
  const branding = site?.branding ?? {};
  const name = site?.name ?? siteConfig.name;
  const image = invert ? (branding.logo_alt ?? branding.logo) : branding.logo;
  const showWordmark = branding.show_wordmark !== false || !image;
  const subline = branding.wordmark_subline ?? "Mindset · Growth · Confidence";
  return (
    <Link
      to="/"
      className={cn(
        "group inline-flex items-center rounded-md",
        header ? "gap-2.5 sm:gap-3" : "gap-3",
      )}
      aria-label={`${name} — home`}
    >
      {image ? (
        <img
          src={image.src}
          srcSet={image.srcset || undefined}
          sizes="160px"
          width={image.width}
          height={image.height}
          alt=""
          className={cn("h-10 w-auto", !showWordmark && "h-12")}
        />
      ) : (
        <LogoMark className={header ? "size-8 sm:size-9" : undefined} />
      )}
      {showWordmark && (
        <span className="flex flex-col leading-none">
          <span
            className={cn(
              "font-serif font-medium tracking-tight",
              header
                ? "text-[1.1rem] sm:text-[1.3rem] xl:text-[1.2rem]"
                : "text-[1.2rem] sm:text-[1.3rem]",
              invert ? "text-ivory" : "text-charcoal",
            )}
          >
            {name}
          </span>
          {subline && (
            <span
              className={cn(
                "mt-1 text-[0.65rem] font-semibold uppercase",
                header
                  ? "tracking-[0.12em] sm:tracking-[0.22em] xl:text-[0.6rem] xl:tracking-[0.14em]"
                  : "tracking-[0.22em]",
                invert ? "text-gold-300" : "text-sage-700",
              )}
            >
              {subline}
            </span>
          )}
        </span>
      )}
    </Link>
  );
}

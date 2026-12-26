import { formatMoney, spokenMoney } from "@/commerce/currency";

/** A price as shoppers read it ("$19.99"), announced with its currency name. */
export function Money({ value, negative = false, className }) {
  if (!value) return null;
  const text = `${negative ? "−" : ""}${formatMoney(value)}`;
  return (
    <span className={className}>
      <span aria-hidden>{text}</span>
      <span className="sr-only">
        {negative ? "minus " : ""}
        {spokenMoney(value)}
      </span>
    </span>
  );
}

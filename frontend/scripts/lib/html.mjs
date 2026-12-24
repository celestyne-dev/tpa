/**
 * Matches each <script ...>...</script> element (attributes in group 1, body in group 2).
 * Tag names are case-insensitive, and an end tag may carry whitespace or junk before ">"
 * (`</script >`, `</SCRIPT foo>`), which browsers still treat as the end of the script.
 */
export const SCRIPT_ELEMENT = /<script\b([^>]*)>([\s\S]*?)<\/script\b[^>]*>/gi;

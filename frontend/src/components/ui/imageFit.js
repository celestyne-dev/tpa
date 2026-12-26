/** Width ÷ height of an image, when known. */
export function ratioOf(image) {
  return image?.width && image?.height ? image.width / image.height : null;
}

/**
 * How an image should fill a frame of the given ratio: "object-cover" only when the image
 * is close to the frame's shape (so cropping removes nothing meaningful), otherwise
 * "object-contain" — portrait and square quote graphics are never cut down to a landscape
 * strip. Unknown sizes keep the cover behaviour of photos.
 */
export function imageFit(image, frameRatio, tolerance = 0.18) {
  const r = ratioOf(image);
  if (!r) return "object-cover";
  return Math.abs(r - frameRatio) / frameRatio <= tolerance ? "object-cover" : "object-contain";
}

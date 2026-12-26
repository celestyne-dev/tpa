# Production verification (read-only)

The verification command (provided with the approved merge commit) changes nothing. It checks:

- the three services are active and run the new checkout; `/health` reports the release;
- the worker builds the new frontend; the frontend-only override is still present (superseded);
- the image worker heartbeat carries the new release id;
- database revision `a9e4c7b2d518`;
- the live release contains Commerce Studio, has 755/644 permissions and is served;
- public pages answer; private files are not readable; admin and account APIs refuse
  anonymous visitors; `/api/v1/shop/status` reports currency availability;
- the checkout mode is unchanged and USD is not payable unless confirmed.

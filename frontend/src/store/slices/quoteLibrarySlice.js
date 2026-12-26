import { createAsyncThunk, createSlice } from "@reduxjs/toolkit";
import { serializeError, shouldFetch, Status } from "../status";

/**
 * The structured quote library (prerendered pages): keyed entries.
 *   "home:quotes" · "home:affirmations" · "term:<kind>:<slug>:<page>" · "quote:<slug>" · "daily"
 */
export const quoteKeys = {
  home: (page) => `home:${page}`,
  term: (kind, slug, page = 1) => `term:${kind}:${slug}:${page}`,
  quote: (slug) => `quote:${slug}`,
  daily: () => "daily",
};

function request(api, key) {
  const [kind, ...rest] = key.split(":");
  if (kind === "home") return api.quoteHome(rest[0]);
  if (kind === "term") return api.quoteTerm(rest[0], rest[1], { page: rest[2] || 1 });
  if (kind === "quote") return api.quoteRecord(rest.join(":"));
  return api.quoteDaily();
}

export const fetchQuoteData = createAsyncThunk(
  "quoteLibrary/fetch",
  async ({ key }, { extra, rejectWithValue }) => {
    try {
      const { data, meta } = await request(extra.api, key);
      return { data, meta: meta ?? {} };
    } catch (error) {
      return rejectWithValue(serializeError(error));
    }
  },
  {
    condition: ({ key, force }, { getState }) =>
      shouldFetch(getState().quoteLibrary.byKey[key], force),
  },
);

const quoteLibrarySlice = createSlice({
  name: "quoteLibrary",
  initialState: { byKey: {} },
  reducers: {},
  extraReducers: (builder) => {
    builder
      .addCase(fetchQuoteData.pending, (state, action) => {
        const { key } = action.meta.arg;
        state.byKey[key] = { ...state.byKey[key], status: Status.loading, error: null };
      })
      .addCase(fetchQuoteData.fulfilled, (state, action) => {
        state.byKey[action.meta.arg.key] = {
          status: Status.succeeded,
          error: null,
          ...action.payload,
        };
      })
      .addCase(fetchQuoteData.rejected, (state, action) => {
        state.byKey[action.meta.arg.key] = {
          status: Status.failed,
          error: action.payload ?? serializeError(action.error),
        };
      });
  },
});

export const selectQuoteData = (key) => (state) => state.quoteLibrary.byKey[key];
export default quoteLibrarySlice.reducer;

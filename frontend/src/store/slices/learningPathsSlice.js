import { createAsyncThunk, createSlice } from "@reduxjs/toolkit";
import { serializeError, shouldFetch, Status } from "../status";

/** Published learning paths (prerendered). */
export const fetchLearningPaths = createAsyncThunk(
  "learningPaths/fetchAll",
  async (_arg, { extra, rejectWithValue }) => {
    try {
      const { data, meta } = await extra.api.getLearningPaths();
      return { items: data, meta: meta ?? {} };
    } catch (error) {
      return rejectWithValue(serializeError(error));
    }
  },
  { condition: (arg, { getState }) => shouldFetch(getState().learningPaths, arg?.force) },
);

/** One published learning path page. */
export const fetchLearningPath = createAsyncThunk(
  "learningPaths/fetchOne",
  async ({ slug }, { extra, rejectWithValue }) => {
    try {
      return (await extra.api.getLearningPath(slug)).data;
    } catch (error) {
      return rejectWithValue(serializeError(error));
    }
  },
  {
    condition: ({ slug, force }, { getState }) =>
      shouldFetch(getState().learningPaths.bySlug[slug], force),
  },
);

const learningPathsSlice = createSlice({
  name: "learningPaths",
  initialState: { items: [], meta: {}, status: Status.idle, error: null, bySlug: {} },
  reducers: {},
  extraReducers: (builder) => {
    builder
      .addCase(fetchLearningPaths.pending, (state) => {
        state.status = Status.loading;
        state.error = null;
      })
      .addCase(fetchLearningPaths.fulfilled, (state, action) => {
        state.status = Status.succeeded;
        state.items = action.payload.items;
        state.meta = action.payload.meta;
      })
      .addCase(fetchLearningPaths.rejected, (state, action) => {
        state.status = Status.failed;
        state.error = action.payload ?? serializeError(action.error);
      })
      .addCase(fetchLearningPath.pending, (state, action) => {
        const { slug } = action.meta.arg;
        state.bySlug[slug] = { ...state.bySlug[slug], status: Status.loading, error: null };
      })
      .addCase(fetchLearningPath.fulfilled, (state, action) => {
        state.bySlug[action.meta.arg.slug] = {
          status: Status.succeeded,
          error: null,
          data: action.payload,
        };
      })
      .addCase(fetchLearningPath.rejected, (state, action) => {
        state.bySlug[action.meta.arg.slug] = {
          status: Status.failed,
          error: action.payload ?? serializeError(action.error),
        };
      });
  },
});

export const selectLearningPaths = (state) => state.learningPaths;
export const selectLearningPath = (slug) => (state) => state.learningPaths.bySlug[slug];
export default learningPathsSlice.reducer;

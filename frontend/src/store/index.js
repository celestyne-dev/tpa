import { combineReducers, configureStore } from "@reduxjs/toolkit";
import { createAdminApi } from "@/services/adminApi";
import { createContentApi } from "@/services/contentApi";
import { createShopApi } from "@/services/shopApi";
import articles from "./slices/articlesSlice";
import quotes from "./slices/quotesSlice";
import auth, { sessionExpired } from "./slices/authSlice";
import authors from "./slices/authorsSlice";
import courses from "./slices/coursesSlice";
import learningPaths from "./slices/learningPathsSlice";
import quoteLibrary from "./slices/quoteLibrarySlice";
import customer from "./slices/customerSlice";
import mediaKit from "./slices/mediaKitSlice";
import memberships from "./slices/membershipsSlice";
import pages from "./slices/pagesSlice";
import products from "./slices/productsSlice";
import site from "./slices/siteSlice";
import topics from "./slices/topicsSlice";

/**
 * Redux holds shared state: public server content (prerendered, serialised
 * into the HTML and hydrated) and the admin session profile. Local UI state
 * and individual admin screens' data stay in components.
 */
export const rootReducer = combineReducers({
  site,
  topics,
  articles,
  quotes,
  authors,
  products,
  courses,
  learningPaths,
  quoteLibrary,
  pages,
  mediaKit,
  memberships,
  auth,
  customer,
});

export function createAppStore({
  preloadedState,
  api = createContentApi(),
  adminApi = createAdminApi(),
  shopApi = createShopApi(),
} = {}) {
  const store = configureStore({
    reducer: rootReducer,
    preloadedState,
    middleware: (getDefault) =>
      getDefault({ thunk: { extraArgument: { api, adminApi, shopApi } } }),
  });
  adminApi.onSessionExpired?.(() => store.dispatch(sessionExpired()));
  return store;
}

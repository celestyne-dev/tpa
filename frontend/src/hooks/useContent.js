import { useCallback, useEffect } from "react";
import { useDispatch, useSelector } from "react-redux";
import {
  fetchArticle,
  fetchArticles,
  selectArticle,
  selectArticleList,
} from "@/store/slices/articlesSlice";
import {
  fetchAuthor,
  fetchAuthors,
  selectAuthor,
  selectAuthorList,
} from "@/store/slices/authorsSlice";
import {
  fetchCourse,
  fetchCourses,
  selectCourse,
  selectCourses,
} from "@/store/slices/coursesSlice";
import {
  fetchLearningPath,
  fetchLearningPaths,
  selectLearningPath,
  selectLearningPaths,
} from "@/store/slices/learningPathsSlice";
import { fetchQuoteData, selectQuoteData } from "@/store/slices/quoteLibrarySlice";
import { fetchPage, selectPage } from "@/store/slices/pagesSlice";
import {
  fetchQuoteCollection,
  fetchQuoteCollections,
  selectQuoteCollection,
  selectQuoteList,
} from "@/store/slices/quotesSlice";
import {
  fetchCollection,
  fetchProduct,
  fetchProducts,
  selectCollection,
  selectProduct,
  selectProducts,
} from "@/store/slices/productsSlice";
import { fetchMediaKit, selectMediaKit } from "@/store/slices/mediaKitSlice";
import { fetchMemberships, selectMemberships } from "@/store/slices/membershipsSlice";
import { fetchSite, selectSite } from "@/store/slices/siteSlice";
import { fetchTopic, fetchTopics, selectTopic, selectTopicList } from "@/store/slices/topicsSlice";
import { Status } from "@/store/status";

const idle = { status: Status.idle, error: null };

/** Normalises a store entry into { data, status, error, isLoading, isError, isNotFound, retry }. */
function useResource(entry, load, deps, pickData) {
  const dispatch = useDispatch();
  useEffect(() => {
    dispatch(load());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  const retry = useCallback(() => dispatch(load(true)), [dispatch, load]);
  const state = entry ?? idle;
  return {
    data: state.status === Status.succeeded ? pickData(state) : null,
    status: state.status,
    error: state.error,
    isLoading: state.status === Status.idle || state.status === Status.loading,
    isError: state.status === Status.failed,
    isNotFound: state.status === Status.failed && state.error?.status === 404,
    retry,
  };
}

export function useSite() {
  const entry = useSelector(selectSite);
  const load = useCallback((force) => fetchSite({ force }), []);
  return useResource(entry, load, [load], (s) => s.data);
}

/**
 * The published media kit. `data` is the kit, or null while loading, when it isn't
 * published (`isUnpublished`) or when the request failed (`isError`).
 */
export function useMediaKit() {
  const entry = useSelector(selectMediaKit);
  const load = useCallback((force) => fetchMediaKit({ force }), []);
  const resource = useResource(entry, load, [load], (s) => s.data);
  return {
    ...resource,
    isUnpublished: resource.status === Status.succeeded && !resource.data,
  };
}

export function useMemberships() {
  const entry = useSelector(selectMemberships);
  const load = useCallback((force) => fetchMemberships({ force }), []);
  return useResource(entry, load, [load], (s) => s.data);
}

export function useTopics() {
  const entry = useSelector(selectTopicList);
  const load = useCallback((force) => fetchTopics({ force }), []);
  return useResource(entry, load, [load], (s) => s.items);
}

export function useTopic(slug) {
  const entry = useSelector(selectTopic(slug));
  const load = useCallback((force) => fetchTopic({ slug, force }), [slug]);
  return useResource(entry, load, [load], (s) => s.data);
}

export function useArticles({ topic, featured, page = 1, pageSize = 12 } = {}) {
  const query = { topic, featured, page, pageSize };
  const entry = useSelector(selectArticleList(query));
  const load = useCallback(
    (force) => fetchArticles({ topic, featured, page, pageSize, force }),
    [topic, featured, page, pageSize],
  );
  const result = useResource(entry, load, [load], (s) => s.items);
  return { ...result, pagination: entry?.pagination ?? null };
}

export function useQuoteCollections({ topic, q, featured, page = 1, pageSize = 12 } = {}) {
  const query = { topic, q, featured, page, pageSize };
  const entry = useSelector(selectQuoteList(query));
  const load = useCallback(
    (force) => fetchQuoteCollections({ topic, q, featured, page, pageSize, force }),
    [topic, q, featured, page, pageSize],
  );
  const result = useResource(entry, load, [load], (s) => s.items);
  return { ...result, pagination: entry?.pagination ?? null, topics: entry?.topics ?? [] };
}

export function useQuoteCollection(slug) {
  const entry = useSelector(selectQuoteCollection(slug));
  const load = useCallback((force) => fetchQuoteCollection({ slug, force }), [slug]);
  return useResource(entry, load, [load], (s) => s.data);
}

export function useArticle(slug) {
  const entry = useSelector(selectArticle(slug));
  const load = useCallback((force) => fetchArticle({ slug, force }), [slug]);
  return useResource(entry, load, [load], (s) => ({
    article: s.article,
    related: s.related,
    relatedQuotes: s.relatedQuotes ?? [],
    adjacent: s.adjacent ?? null,
    sidebar: s.sidebar ?? [],
  }));
}

/** A public author page (page N of their articles). */
export function useAuthor(slug, page = 1) {
  const entry = useSelector(selectAuthor(slug, page));
  const load = useCallback((force) => fetchAuthor({ slug, page, force }), [slug, page]);
  const result = useResource(entry, load, [load], (s) => ({
    author: s.author,
    articles: s.articles,
  }));
  return { ...result, pagination: entry?.pagination ?? null };
}

/** Writers with an author page (name, bio, portrait, article count). */
export function useAuthors() {
  const entry = useSelector(selectAuthorList);
  const load = useCallback((force) => fetchAuthors({ force }), []);
  return useResource(entry, load, [load], (s) => s.items);
}

export function useProducts() {
  const entry = useSelector(selectProducts);
  const load = useCallback((force) => fetchProducts({ force }), []);
  const result = useResource(entry, load, [load], (s) => s.items);
  return { ...result, meta: entry?.meta ?? {} };
}

/** One published product (detail page). */
export function useProduct(slug) {
  const entry = useSelector(selectProduct(slug));
  const load = useCallback((force) => fetchProduct({ slug, force }), [slug]);
  return useResource(entry, load, [load], (s) => s.data);
}

export function useCollection(slug) {
  const entry = useSelector(selectCollection(slug));
  const load = useCallback((force) => fetchCollection({ slug, force }), [slug]);
  return useResource(entry, load, [load], (s) => s.data);
}

/** The published course catalogue (prerendered). */
export function useCourses() {
  const entry = useSelector(selectCourses);
  const load = useCallback((force) => fetchCourses({ force }), []);
  const result = useResource(entry, load, [load], (s) => s.items);
  return { ...result, meta: entry?.meta ?? {} };
}

/** One published course page. */
export function useCourse(slug) {
  const entry = useSelector(selectCourse(slug));
  const load = useCallback((force) => fetchCourse({ slug, force }), [slug]);
  return useResource(entry, load, [load], (s) => s.data);
}

/** Published learning paths. */
export function useLearningPaths() {
  const entry = useSelector(selectLearningPaths);
  const load = useCallback((force) => fetchLearningPaths({ force }), []);
  return useResource(entry, load, [load], (s) => s.items);
}

/** One published learning path. */
export function useLearningPath(slug) {
  const entry = useSelector(selectLearningPath(slug));
  const load = useCallback((force) => fetchLearningPath({ slug, force }), [slug]);
  return useResource(entry, load, [load], (s) => s.data);
}

/** A published CMS page by path (resolved sections; drafts are never returned). */
export function usePage(path) {
  const entry = useSelector(selectPage(path));
  const load = useCallback((force) => fetchPage({ path, force }), [path]);
  return useResource(entry, load, [load], (s) => s.data);
}

/** Quote library data by key (see quoteLibrarySlice.quoteKeys). */
export function useQuoteData(key) {
  const entry = useSelector(selectQuoteData(key));
  const load = useCallback((force) => fetchQuoteData({ key, force }), [key]);
  const result = useResource(entry, load, [load], (s) => s.data);
  return { ...result, meta: entry?.meta ?? {} };
}

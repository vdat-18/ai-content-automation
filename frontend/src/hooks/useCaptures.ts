import { useQuery } from "@tanstack/react-query";
import { getJson } from "../services/http";
import type { CommentAnalysis, CommentIdea, KeywordSeed, SeedIdea } from "../types/captures";

export const useKeywordSeeds = () =>
  useQuery({ queryKey: ["keywords"], queryFn: ({ signal }) => getJson<KeywordSeed[]>("/api/v1/keywords", signal) });

export const useSeedIdeas = () =>
  useQuery({ queryKey: ["keywords", "ideas"], queryFn: ({ signal }) => getJson<SeedIdea[]>("/api/v1/keywords/seed-ideas", signal) });

/** The comments of one ledger post; loaded only once its panel is opened. */
export const usePostComments = (postId: string, enabled: boolean) =>
  useQuery({
    queryKey: ["post-comments", postId],
    queryFn: ({ signal }) => getJson<CommentAnalysis>(`/api/v1/comments/posts/${postId}`, signal),
    enabled,
  });

/** Unanswered viewer questions under the product's own videos, best first. */
export const useCommentIdeas = (productId: string) =>
  useQuery({ queryKey: ["comment-ideas", productId], queryFn: ({ signal }) => getJson<CommentIdea[]>(`/api/v1/products/${productId}/comment-ideas`, signal) });

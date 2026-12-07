export type SuggestionKind = "suggestion" | "related" | "others_searched";

export interface SeedSuggestion {
  term: string;
  kind: SuggestionKind;
  /** how many captures of the seed showed it */
  seen: number;
}

export interface KeywordSeed {
  seed: string;
  captured_at: string;
  captures: number;
  suggestions: SeedSuggestion[];
}

export interface SeedIdea {
  seed: string;
  kind: "title" | "category";
  product_id: string;
}

export interface CommentEntry {
  comment_id: string;
  text: string;
  likes: number | null;
  time_text: string | null;
  author_replied: boolean;
  topics: string[];
}

export interface CommentAnalysis {
  total: number;
  questions: number;
  unanswered_questions: number;
  doubts: number;
  unanswered_doubts: number;
  topics: { topic: string; label: string; count: number; unanswered: number }[];
  top_unanswered: CommentEntry[];
  top_doubts: CommentEntry[];
  captured_at: string | null;
}

export interface CommentIdea {
  question: string;
  likes: number;
  count: number;
  seed: string;
}

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Clapperboard } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { ErrorNote } from "../../components/ui";
import { API } from "../../hooks/useStudio";
import { newProjectId } from "../../lib/studio";
import { postJson } from "../../services/http";
import type { TrendProduct } from "../../types/trends";

const WHY_NOT = "Not collected yet: open this product on TikTok Shop with the extension, then it matches this row.";

/** Starts a video for a ranked product the way the Products page does: select it, open the studio. */
export function MakeVideo({ product }: { product: TrendProduct }) {
  const navigate = useNavigate();
  const client = useQueryClient();
  const start = useMutation({
    mutationFn: (productId: string) => postJson(`${API}/${productId}/select`),
    onSuccess: (_data, productId) => {
      void client.invalidateQueries({ queryKey: ["product-selections"] });
      navigate(`/studio/${newProjectId(productId)}`);
    },
  });
  const productId = product.product_id;
  return (
    <div className="stack" style={{ gap: 4 }}>
      <button
        className="btn btn-sm btn-primary"
        disabled={!productId || start.isPending}
        title={productId ? `Start a video for ${product.product_title ?? productId}` : WHY_NOT}
        onClick={() => productId && start.mutate(productId)}
      >
        <Clapperboard size={14} aria-hidden="true" />Make a video
      </button>
      {!productId && <span className="muted small">{WHY_NOT}</span>}
      <ErrorNote error={start.error} />
    </div>
  );
}

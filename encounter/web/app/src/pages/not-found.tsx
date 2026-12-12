import { Link } from "react-router";
import { EmptyState } from "@/components/app/states";
import { Button } from "@/components/ui/button";

export default function NotFoundPage() {
  return (
    <EmptyState title="This page doesn't exist" action={<Button asChild size="sm"><Link to="/">Go to episodes</Link></Button>}>
      Check the address, or use the sidebar.
    </EmptyState>
  );
}

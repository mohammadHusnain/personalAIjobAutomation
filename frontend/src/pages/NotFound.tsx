import { Compass } from "lucide-react";
import { Link } from "react-router-dom";
import { EmptyState } from "../components/ui";

export default function NotFound() {
  return (
    <EmptyState icon={<Compass className="size-10" />} title="Page not found">
      <Link to="/" className="font-medium text-indigo-600 hover:text-indigo-800">
        Back to the overview
      </Link>
    </EmptyState>
  );
}

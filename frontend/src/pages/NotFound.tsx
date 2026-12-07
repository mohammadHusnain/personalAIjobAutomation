import { Compass } from "lucide-react";
import { ButtonLink, EmptyState } from "../components/ui";

export default function NotFound() {
  return (
    <EmptyState icon={<Compass />} title="Page not found" action={<ButtonLink to="/" variant="primary">Back to the overview</ButtonLink>}>
      That address doesn't match any page in the app.
    </EmptyState>
  );
}

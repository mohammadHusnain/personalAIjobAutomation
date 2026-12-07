import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { NOT_VISITED } from "../../lib/visits";
import { EligibilityBadge } from "./badge";
import { PostingButton, SaveToggle } from "./job-actions";
import { Dialog, TooltipProvider } from "./overlay";
import { ScoreRing } from "./score";

describe("PostingButton", () => {
  it("is a primary 'View job' link that opens safely in a new tab", async () => {
    const onOpen = vi.fn();
    const parent = vi.fn();
    render(<div onClick={parent}><PostingButton href="https://jobs.example.com/1" visit={NOT_VISITED} onOpen={onOpen} /></div>);
    const link = screen.getByRole("link", { name: /view job/i });
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    link.addEventListener("click", (e) => e.preventDefault());
    await userEvent.click(link);
    expect(onOpen).toHaveBeenCalledOnce();
    expect(parent).not.toHaveBeenCalled();               // doesn't also open the card
  });

  it("shows a muted 'Visited' state with the visit count", () => {
    render(<PostingButton href="https://jobs.example.com/1" onOpen={() => {}}
      visit={{ visited: true, visit_count: 2, first_visited_at: "", last_visited_at: "" }} />);
    const link = screen.getByRole("link", { name: /visited/i });
    expect(link.title).toContain("2 times");
    expect(link.title).toContain("not the same as applying");
  });

  it("renders nothing for unsafe URLs", () => {
    const { container } = render(<PostingButton href="javascript:alert(1)" visit={NOT_VISITED} onOpen={() => {}} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("SaveToggle", () => {
  it("exposes its state with aria-pressed", async () => {
    function Harness() {
      const [saved, setSaved] = useState(false);
      return <TooltipProvider><SaveToggle saved={saved} onToggle={() => setSaved(!saved)} /></TooltipProvider>;
    }
    render(<Harness />);
    const btn = screen.getByRole("button", { name: "Save job" });
    expect(btn).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(btn);
    expect(screen.getByRole("button", { name: /saved/i })).toHaveAttribute("aria-pressed", "true");
  });
});

describe("Dialog", () => {
  it("is labelled, moves focus inside and closes on Escape", async () => {
    const onClose = vi.fn();
    render(<Dialog open title="Add company" onClose={onClose}><input aria-label="Name" /></Dialog>);
    const dialog = screen.getByRole("dialog", { name: "Add company" });
    expect(dialog).toContainElement(document.activeElement as HTMLElement);
    await userEvent.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalled();
  });
});

describe("status is never shown by color alone", () => {
  it("eligibility badges carry words", () => {
    render(<><EligibilityBadge status="New" /><EligibilityBadge status="Unverified" /><EligibilityBadge status="Ineligible" /></>);
    expect(screen.getByText("Eligible")).toBeInTheDocument();
    expect(screen.getByText("Needs check")).toBeInTheDocument();
    expect(screen.getByText("Ineligible")).toBeInTheDocument();
  });

  it("the pre-score ring says it is not an AI score", () => {
    render(<><ScoreRing score={null} preScore={70} /><ScoreRing score={88} /></>);
    expect(screen.getByRole("img", { name: /pre-score 70.*not scored by claude/i })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /claude match score 88/i })).toBeInTheDocument();
  });
});

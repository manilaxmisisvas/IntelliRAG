import * as D from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { Button } from "./button";
export function Dialog({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: React.ReactNode;
}) {
  return (
    <D.Root open onOpenChange={(open) => !open && close()}>
      <D.Portal>
        <D.Overlay className="shade" />
        <D.Content aria-describedby={undefined} className="modal">
          <div className="flex justify-between items-center mb-5">
            <D.Title className="text-xl font-semibold">{title}</D.Title>
            <D.Close asChild>
              <Button size="icon" variant="ghost" aria-label="Close">
                <X />
              </Button>
            </D.Close>
          </div>
          {children}
        </D.Content>
      </D.Portal>
    </D.Root>
  );
}

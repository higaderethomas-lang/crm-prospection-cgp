/**
 * Éditeur de texte riche (Tiptap) pour la rédaction des documents
 * réglementaires. Barre d'outils fixe
 * et minimale : gras, italique, liste à puces, liste numérotée -
 * suffisant pour du contenu de document, pas un traitement de texte complet.
 */
import { useEffect } from "react";
import { EditorContent, useEditor } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import { Bold, Italic, List, ListOrdered } from "lucide-react";
import { Toggle } from "@/components/ui/toggle";

/* La hauteur minimale et le padding portent sur la zone éditable elle-même
   (attributs ProseMirror), pas sur le cadre : sur le cadre, les 170 px du bas
   ne sont pas une cible de clic et l'éditeur ne prend jamais le focus. */
const CLASSES_ZONE_EDITABLE =
  "prose prose-sm max-w-none p-3 min-h-[200px] focus-visible:outline-none";

export function EditeurTexteRiche({
  contenu,
  onChange,
  lecture_seule = false,
}: {
  contenu: string;
  onChange: (html: string) => void;
  lecture_seule?: boolean;
}) {
  const editeur = useEditor({
    extensions: [StarterKit],
    content: contenu,
    editable: !lecture_seule,
    editorProps: { attributes: { class: CLASSES_ZONE_EDITABLE } },
    onUpdate: ({ editor }) => onChange(editor.getHTML()),
  });

  /* `useEditor` sans tableau de dépendances réinjecte `editable: this.editor
     .isEditable` à chaque rendu (@tiptap/react 3.30,
     EditorInstanceManager.onRender) : l'option passée aux rendus suivants est
     ignorée, seul l'état initial compte. La transition brouillon -> finalisé
     laisserait donc un document figé encore éditable. `setEditable` est le
     chemin prévu, et il préserve la sélection (contrairement à un remontage
     via des `deps`). */
  useEffect(() => {
    // Second argument : `setEditable` émet un `update` par défaut, ce qui
    // remonterait un faux onChange au montage et à la finalisation, donc un
    // PATCH d'un contenu inchangé - rejeté en 409 sur un document figé.
    editeur?.setEditable(!lecture_seule, false);
  }, [editeur, lecture_seule]);

  if (!editeur) return null;

  return (
    <div
      className="rounded-lg border"
      onClick={() => {
        if (!lecture_seule && !editeur.isFocused) editeur.commands.focus("end");
      }}
    >
      {!lecture_seule && (
        <div className="flex items-center gap-1 border-b p-1.5">
          <Toggle
            size="sm"
            pressed={editeur.isActive("bold")}
            onPressedChange={() => editeur.chain().focus().toggleBold().run()}
          >
            <Bold className="h-3.5 w-3.5" />
          </Toggle>
          <Toggle
            size="sm"
            pressed={editeur.isActive("italic")}
            onPressedChange={() => editeur.chain().focus().toggleItalic().run()}
          >
            <Italic className="h-3.5 w-3.5" />
          </Toggle>
          <Toggle
            size="sm"
            pressed={editeur.isActive("bulletList")}
            onPressedChange={() => editeur.chain().focus().toggleBulletList().run()}
          >
            <List className="h-3.5 w-3.5" />
          </Toggle>
          <Toggle
            size="sm"
            pressed={editeur.isActive("orderedList")}
            onPressedChange={() => editeur.chain().focus().toggleOrderedList().run()}
          >
            <ListOrdered className="h-3.5 w-3.5" />
          </Toggle>
        </div>
      )}
      <EditorContent editor={editeur} />
    </div>
  );
}

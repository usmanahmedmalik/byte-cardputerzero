"""Compact conversation reader and compose box, with measured text wrapping."""

def wrap_text(renderer, value):
    lines = []
    for paragraph in value.splitlines() or [""]:
        line = ""
        for word in paragraph.split():
            if line and renderer.draw_context.textlength(line+" "+word, font=renderer.fonts[12]) > 294:
                lines.append(line)
                line = ""
            while renderer.draw_context.textlength(word, font=renderer.fonts[12]) > 294:
                split = 1
                while split < len(word) and renderer.draw_context.textlength(word[:split+1], font=renderer.fonts[12]) <= 294:
                    split += 1
                lines.append(word[:split])
                word = word[split:]
            line = (line+" "+word).strip()
        lines.append(line)
    return lines


def render_chat(renderer, app, now):
    chat = app.chat
    d = renderer.draw_context
    busy = chat and chat.busy
    status = "Thinking" + "." * (1+int(now*2)%3) if busy else "Connection problem" if chat and chat.error and chat.client else "Ready" if chat and chat.client else "Setup needed"
    saved = bool(chat and chat.save_history)
    renderer.text((12,32), status, 10, renderer.muted)
    renderer.text((308,32), "History ON" if saved else "History OFF", 10, renderer.muted, "ra")
    rows = tuple((row["role"],row["content"]) for row in chat.messages) if chat else ()
    error = chat.error if chat else ""
    key = (rows,error)
    if getattr(renderer,"_chat_key",None) != key:
        renderer._chat_key = key
        lines=[]
        for role, value in rows:
            lines += wrap_text(renderer,("You: " if role=="user" else "Byte: ")+value)
            lines.append("")
        if error:
            lines += wrap_text(renderer,error)
        if not lines:
            lines = wrap_text(renderer,"Hi, human. What are we working on?" if chat and chat.client else
                              "Set up OmniRoute in SSH: byte-cardputerzero --configure-ai. Use the Mac IP, then reopen Byte.")
        renderer._chat_lines=lines
    lines=renderer._chat_lines
    app.chat_scroll=min(app.chat_scroll,max(0,len(lines)-5))
    end=max(5,len(lines)-app.chat_scroll)
    for index,line in enumerate(lines[max(0,end-5):end]):
        renderer.text((12,47+index*12),line,12)
    d.rounded_rectangle((10,111,310,142),4,fill=renderer.panel)
    if app.chat_clear_confirm:
        renderer.text((160,127),"Clear this conversation?",12,anchor="mm")
        renderer.footer("Enter Clear    Esc Cancel")
        return
    if app.chat_compose:
        offset=max(0,app.chat_cursor-34)
        while d.textlength(app.chat_draft[offset:app.chat_cursor],font=renderer.fonts[12]) > 270:
            offset += 1
        value=app.chat_draft[offset:]
        while value and d.textlength(value,font=renderer.fonts[12])>278:
            value=value[:-1]
        if not app.chat_draft:
            renderer.text((18,120),"Type a message...",12,renderer.muted)
        else:
            renderer.text((18,120),value,12)
        cursor=app.chat_draft[offset:app.chat_cursor]
        x=18+d.textlength(cursor,font=renderer.fonts[12])
        if int(now*2)%2==0:
            d.line((min(x,300),119,min(x,300),135),fill=renderer.fg)
        renderer.footer("Enter Send    Tab Read    Esc Back")
    else:
        renderer.text((160,127),"Enter / Tab to write a message",12,renderer.muted,"mm")
        renderer.footer("F/X Scroll   S Save   N New   Esc Back")

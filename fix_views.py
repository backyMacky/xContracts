with open('rizz/pages/views.py', 'r', encoding='utf-8') as file:
    content = file.read()

# Fix the problematic line
fixed_content = content.replace('combined_text = f"\n\n".join', 'combined_text = "\\n\\n".join')

with open('rizz/pages/views.py', 'w', encoding='utf-8') as file:
    file.write(fixed_content)

print("File has been fixed successfully.") 
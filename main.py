"""Equine Endoscopy desktop entry point."""
import argparse
import tkinter as tk
from tkinter import messagebox


def main():
    parser = argparse.ArgumentParser(description='Equine Endoscopy capture workstation')
    parser.add_argument('--demo', action='store_true', help='use a synthetic feed and a separate local library')
    args = parser.parse_args()
    root = tk.Tk()
    root.title('Equine Endoscopy')
    width = min(1120, root.winfo_screenwidth() - 36)
    height = min(720, root.winfo_screenheight() - 78)
    root.geometry(f'{width}x{height}')
    root.minsize(740, 520)
    root.configure(bg='#101821')
    tk.Label(root, text='Starting Equine Endoscopy…', bg='#101821', fg='#dce7ed',
             font=('TkDefaultFont', 15)).place(relx=.5, rely=.5, anchor='center')
    root.update()
    try:
        from endoscopy.ui import App
        app = App(root, args.demo)
    except Exception as error:
        messagebox.showerror('Could not start Equine Endoscopy', str(error), parent=root)
        root.destroy()
        raise
    root.mainloop()


if __name__ == '__main__':
    main()

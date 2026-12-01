# Module owner: Ayush More (G2) · AI-assisted, see README → AI usage
import pandas as pd

# Read the three CSV files
rooms = pd.read_csv("data/raw/rooms.csv")
faculty = pd.read_csv("data/raw/faculty.csv")
timetable = pd.read_csv("data/raw/timetable.csv")

print("\n========== ROOM DATA ==========")
print(rooms.head())
print("\n========== FACULTY DATA ==========")
print(faculty.head())
print("\n========== TIMETABLE DATA ==========")
print(timetable.head())

print("\n========== DATASET SHAPES ==========")
print("Rooms:", rooms.shape)
print("Faculty:", faculty.shape)
print("Timetable:", timetable.shape)

print("\n========== MISSING VALUES ==========")
print("Rooms:\n", rooms.isnull().sum())
print("Faculty:\n", faculty.isnull().sum())
print("Timetable:\n", timetable.isnull().sum())

print("\n========== DUPLICATE RECORDS ==========")
print("Rooms:", rooms.duplicated().sum())
print("Faculty:", faculty.duplicated().sum())
print("Timetable:", timetable.duplicated().sum())

print("\nDATA INSPECTION COMPLETED!")

import math

L = 7 / 800
P = math.exp(-L * 8)

N = 28
F = 0.005
T5 = 1 / (F * (N - 4))

a = 210
b = 0.03
M80 = a * (1 - math.exp(-b * 80))

mills = 80 * 25 / 20 - 80

print(f"A11 = {L:.5f}")
print(f"A12 = {P:.3f}")
print(f"A13 = {T5:.1f}")
print(f"A14 = {M80:.0f}")
print(f"A15 = {mills:.0f}")

print("\nGoel-Okumoto model")
print("Time(h)    M(t)      Increase")

previous = 0
for t in range(10, 201, 10):
    current = a * (1 - math.exp(-b * t))
    increase = current - previous
    print(f"{t:7d} {current:9.2f} {increase:12.2f}")
    previous = current

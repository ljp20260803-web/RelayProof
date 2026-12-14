from clamp import clamp
for x,y in [(-1,0),(0,0),(4,4),(10,10),(15,10)]:
    assert clamp(x, 0, 10)==y
assert clamp(9, 2, 2) == 2
assert clamp(-5, -4, -2) == -4
print("7 clamp checks passed")
